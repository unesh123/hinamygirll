import { useCallback, useEffect, useRef, useState } from 'react';
import {
  clearPendingFile,
  getInflightUpload,
  getPendingFile,
  getUploadedResult,
  startEagerUpload,
  subscribeAttachmentUpload,
} from '@/components/chat/attachments';
import {
  approveChatRun,
  cancelChatRun,
  deleteBackendConversation,
  fetchConversationMessages,
  isApprovedModelId,
  listBackendConversations,
  pauseChatRun,
  renameBackendConversation,
  resumeChatRun,
  steerChatRun,
  streamAgent,
  syncBackendConversation,
} from '@/lib/agent';
import { runDirector } from '@/lib/director';
import { filmModel, localFilm } from '@/lib/localFilm';
import { isVideoData } from '@/lib/videoTool';
import { load, save } from '@/lib/storage';
import {
  uid,
  type AgentRun,
  type Attachment,
  type Conversation,
  type Depth,
  type Message,
  type PlanStepItem,
  type Run,
  type RunEvent,
} from '@/lib/types';

const KEY = 'hina.conversations';

const persistable = (cs: Conversation[]) =>
  cs.map((c) => ({
    ...c,
    messages: c.messages.map((m) => ({
      ...m,
      attachments: m.attachments?.map((a) => ({
        ...a,
        dataUrl: a.dataUrl && a.dataUrl.length < 400_000 ? a.dataUrl : undefined,
      })),
      agent: m.agent && {
        ...m.agent,
        artifacts: m.agent.artifacts.map((x) =>
          isVideoData(x.data) ? { ...x, data: { ...x.data, images: x.data.images.filter((im) => im.dataUrl.length < 400_000) } } : x,
        ),
      },
    })),
  }));

const titleFrom = (text: string) => {
  const t = text.replace(/\s+/g, ' ').trim();
  return t.length > 48 ? t.slice(0, 46) + '…' : t || 'Untitled session';
};

interface RunSlot {
  msgId: string;
  ctrl: AbortController;
  backendRunId: string | null;
  paused: boolean;
  resumeWaiters: Array<() => void>;
  steerQueue: string[];
}

export function useConversations() {
  const [conversations, setConversations] = useState<Conversation[]>(() => load<Conversation[]>(KEY, []));
  const [activeId, setActiveId] = useState<string | null>(() => conversations[0]?.id ?? null);
  const [streamingIds, setStreamingIds] = useState<Record<string, string>>({});
  const runsRef = useRef<Map<string, RunSlot>>(new Map());
  const pending = useRef('');
  const frame = useRef<number | null>(null);
  const streamingId = activeId ? (streamingIds[activeId] ?? null) : null;
  const anyStreaming = Object.keys(streamingIds).length > 0;

  useEffect(() => {
    if (!anyStreaming) {
      save(KEY, persistable(conversations));
      const cur = conversations.find((c) => c.id === activeId);
      if (cur && cur.messages.length > 0) {
        const projectId = cur.projectId || load<string>('hina.activeProjectId', 'default');
        void syncBackendConversation({ ...cur, projectId });
      }
    }
  }, [conversations, anyStreaming, activeId]);

  useEffect(() => {
    let alive = true;
    void listBackendConversations().then((remote) => {
      if (!alive || !remote?.length) return;
      setConversations((localList) => {
        const byId = new Map(localList.map((c) => [c.id, c]));
        for (const r of remote) {
          const existing = byId.get(r.id);
          if (!existing) byId.set(r.id, r);
          else if (!existing.messages.length && r.title) byId.set(r.id, { ...existing, title: r.title, backendSynced: true });
        }
        return [...byId.values()].sort((a, b) => b.updatedAt - a.updatedAt);
      });
    });
    return () => {
      alive = false;
    };
  }, []);

  const active = conversations.find((c) => c.id === activeId) ?? null;

  useEffect(() => {
    if (!active || active.messages.length > 0 || !active.backendSynced || active.messagesLoaded) return;
    let alive = true;
    void fetchConversationMessages(active.id).then((msgs) => {
      if (!alive || !msgs) return;
      setConversations((cs) =>
        cs.map((c) => (c.id === active.id ? { ...c, messages: msgs, messagesLoaded: true } : c)),
      );
    });
    return () => {
      alive = false;
    };
  }, [active]);

  const patchMessage = useCallback((convId: string, msgId: string, fn: (m: Message) => Message) => {
    setConversations((cs) =>
      cs.map((c) =>
        c.id === convId ? { ...c, updatedAt: Date.now(), messages: c.messages.map((m) => (m.id === msgId ? fn(m) : m)) } : c,
      ),
    );
  }, []);

  const run = useCallback(
    async (convId: string, history: Message[], model: string, depth: Depth, approvedModels?: string[], agentMode = false, visionModel: string | null = null) => {
      const assistantId = uid();
      const r: Run = { id: uid(), model, depth, startedAt: Date.now(), status: 'running', events: [], chunks: 0 };
      const agent: AgentRun | undefined = agentMode && model !== filmModel ? { plan: [], steps: [], artifacts: [], thinking: true } : undefined;
      const assistant: Message = { id: assistantId, role: 'assistant', content: '', run: r, agent, createdAt: Date.now() };
      setConversations((cs) =>
        cs.map((c) => (c.id === convId ? { ...c, messages: [...history, assistant], updatedAt: Date.now() } : c)),
      );
      // Abort any prior run inside THIS same conversation only (other conversations stay running in parallel).
      const prevSlot = runsRef.current.get(convId);
      if (prevSlot) {
        prevSlot.paused = false;
        prevSlot.resumeWaiters.splice(0).forEach((fn) => fn());
        if (prevSlot.backendRunId) void cancelChatRun(prevSlot.backendRunId);
        prevSlot.ctrl.abort();
      }
      const ctrl = new AbortController();
      const slot: RunSlot = {
        msgId: assistantId,
        ctrl,
        backendRunId: null,
        paused: false,
        resumeWaiters: [],
        steerQueue: [],
      };
      runsRef.current.set(convId, slot);
      setStreamingIds((prev) => ({ ...prev, [convId]: assistantId }));
      let sawCompleted = false;
      let sawError = false;
      let sawPartial = false;
      let sawCancelled = false;

      let thinkBuf = '';
      let thinkKind: 'summary' | 'narration' | undefined;
      const flush = () => {
        frame.current = null;
        const text = pending.current;
        const thought = thinkBuf;
        if (!text && !thought) return;
        pending.current = '';
        thinkBuf = '';
        const now = Date.now();
        patchMessage(convId, assistantId, (m) => {
          if (!m.run) return { ...m, content: m.content + text };
          const nextRun = { ...m.run, chunks: m.run.chunks + (text ? 1 : 0) };
          if (thought) {
            nextRun.thinking = (nextRun.thinking ?? '') + thought;
            nextRun.thinkingKind = thinkKind ?? nextRun.thinkingKind;
            nextRun.thinkStart ??= now;
          }
          if (text && nextRun.thinkStart && !nextRun.thinkEnd) nextRun.thinkEnd = now;
          return { ...m, content: m.content + text, run: nextRun };
        });
      };
      const schedule = () => {
        if (frame.current == null) frame.current = requestAnimationFrame(flush);
      };
      const pushEvent = (e: RunEvent) =>
        patchMessage(convId, assistantId, (m) => ({
          ...m,
          run: m.run && {
            ...m.run,
            events: [...m.run.events, e],
            fallbackUsed: e.kind === 'fallback' && e.fallback ? e.fallback : m.run.fallbackUsed,
          },
        }));

      try {
        if (model === filmModel || import.meta.env.VITE_OFFLINE_FILM === '1') {
          if(model !== filmModel) throw new Error('Local Spark is not available. No remote request was sent.');
          const last = history[history.length - 1];
          const result = await localFilm(last.content, last.attachments ?? [], ctrl.signal, content =>
            patchMessage(convId, assistantId, m => ({...m, content})));
          if (ctrl.signal.aborted) throw new Error('Stopped');
          patchMessage(convId, assistantId, m => ({...m,content:result.content,
            run:m.run && {...m.run,status:'completed',artifacts:result.artifacts,endedAt:Date.now()}}));
          return;
        }
        if (agentMode) {
          pushEvent({ kind: 'stage', stage: 'understanding', detail: 'Studio Director · planning with tools', at: Date.now() });
          const projectId = load<string>('hina.activeProjectId', 'default');
          const final = await runDirector(
            history,
            model,
            ctrl.signal,
            (fn) => patchMessage(convId, assistantId, (m) => (m.agent ? { ...m, agent: fn(m.agent) } : m)),
            visionModel,
            { conversationId: convId, projectId },
            {
              waitWhilePaused: async () => {
                while (slot.paused && !ctrl.signal.aborted) {
                  await new Promise<void>((resolve) => {
                    slot.resumeWaiters.push(resolve);
                  });
                }
              },
              drainSteer: () => {
                const items = [...slot.steerQueue];
                slot.steerQueue = [];
                return items;
              },
              onStage: (stage, detail) => {
                pushEvent({ kind: 'stage', stage, detail, at: Date.now() });
              },
            },
            depth,
          );
          pushEvent({ kind: 'stage', stage: 'completed', at: Date.now() });
          patchMessage(convId, assistantId, (m) => ({
            ...m,
            content: final,
            agent: m.agent && { ...m.agent, thinking: false, live: undefined, endedAt: m.agent.endedAt ?? Date.now() },
            run: m.run && { ...m.run, status: 'completed', endedAt: Date.now() },
          }));
          return;
        }
        await streamAgent(
          history,
          { conversationId: convId, model, depth, approvedModels, signal: ctrl.signal },
          {
            onMeta: (meta) => {
              if (meta.backendRunId) slot.backendRunId = meta.backendRunId;
              patchMessage(convId, assistantId, (m) => ({
                ...m,
                run:
                  m.run && {
                    ...m.run,
                    backendRunId: meta.backendRunId ?? m.run.backendRunId,
                    lastSeq: meta.seq ?? m.run.lastSeq,
                    paused: meta.paused ?? m.run.paused,
                  },
              }));
            },
            onDelta: (t) => {
              pending.current += t;
              schedule();
            },
            onThink: (t, kind) => {
              thinkBuf += t;
              if (kind) thinkKind = kind;
              schedule();
            },
            onThinkDone: () => {
              const now = Date.now();
              patchMessage(convId, assistantId, (m) => ({
                ...m,
                run: m.run && { ...m.run, thinkEnd: m.run.thinkEnd ?? now },
              }));
            },
            onPlanUpdate: (id: string, status: PlanStepItem['status'], note?: string) => {
              patchMessage(convId, assistantId, (m) => {
                if (!m.run) return m;
                const events = [...m.run.events];
                for (let idx = events.length - 1; idx >= 0; idx--) {
                  const ev = events[idx];
                  if (ev.kind === 'plan' && ev.planItems?.length) {
                    const updated = ev.planItems.map((it) => (it.id === id ? { ...it, status, ...(note ? { note } : {}) } : it));
                    events[idx] = { ...ev, planItems: updated, steps: updated.map((it) => it.title) };
                    break;
                  }
                }
                return { ...m, run: { ...m.run, events } };
              });
            },
            onArtifact: (art) => {
              patchMessage(convId, assistantId, (m) => {
                if (!m.run) return m;
                const prevArts = m.run.artifacts ?? [];
                const idx = prevArts.findIndex((a) => a.artifactId === art.artifactId);
                const nextArts = idx >= 0 ? prevArts.map((a, i) => (i === idx ? art : a)) : [...prevArts, art];
                return { ...m, run: { ...m.run, artifacts: nextArts } };
              });
            },
            onApprovalResolved: (approvalId, decision) => {
              patchMessage(convId, assistantId, (m) => ({
                ...m,
                run: m.run && {
                  ...m.run,
                  events: m.run.events.map((ev) =>
                    ev.kind === 'approval' && ev.approval?.approvalId === approvalId
                      ? { ...ev, approval: { ...ev.approval, resolved: decision } }
                      : ev,
                  ),
                },
              }));
            },
            onEvent: (e) => {
              if (e.kind === 'stage' && e.stage === 'completed') sawCompleted = true;
              if (e.kind === 'error') sawError = true;
              if (e.kind === 'partial') sawPartial = true;
              if (e.kind === 'cancelled') sawCancelled = true;
              pushEvent(e);
            },
            onModel: (id, unapproved, lite) =>
              patchMessage(convId, assistantId, (m) => ({
                ...m,
                run: m.run && {
                  ...m.run,
                  model: id,
                  lite: Boolean(lite || unapproved),
                  unapproved: unapproved || !isApprovedModelId(id, approvedModels),
                },
              })),
          },
        );
        flush();
        const status: Run['status'] = sawCancelled
          ? 'cancelled'
          : sawError
            ? 'error'
            : sawPartial
              ? 'partial'
              : sawCompleted
                ? 'completed'
                : 'partial';
        patchMessage(convId, assistantId, (m) => ({ ...m, run: m.run && { ...m.run, status, endedAt: Date.now() } }));
      } catch (err) {
        flush();
        const cancelled = ctrl.signal.aborted;
        patchMessage(convId, assistantId, (m) => ({
          ...m,
          content: model === filmModel ? (cancelled ? 'Stop requested. No video attached.' : 'Local film failed.') : m.content,
          agent: m.agent && { ...m.agent, thinking: false, live: undefined, endedAt: m.agent.endedAt ?? Date.now() },
          run: m.run && {
            ...m.run,
            status: cancelled ? 'cancelled' : 'error',
            endedAt: Date.now(),
            events: [
              ...m.run.events,
              {
                kind: cancelled ? 'cancelled' : 'error',
                detail: cancelled ? 'Stopped by you' : (err as Error).message,
                at: Date.now(),
              },
            ],
          },
        }));
      } finally {
        if (frame.current != null) cancelAnimationFrame(frame.current);
        frame.current = null;
        if (runsRef.current.get(convId)?.msgId === assistantId) {
          runsRef.current.delete(convId);
        }
        setStreamingIds((prev) => {
          if (prev[convId] !== assistantId) return prev;
          const next = { ...prev };
          delete next[convId];
          return next;
        });
      }
    },
    [patchMessage],
  );

  const send = useCallback(
    async (content: string, attachments: Attachment[], model: string, depth: Depth, approvedModels?: string[], agentMode = false, visionModel: string | null = null) => {
      const userId = uid();
      const user: Message = { id: userId, role: 'user', content, attachments, createdAt: Date.now() };
      let convId = activeId;
      let baseMessages: Message[];
      if (!active) {
        convId = uid();
        baseMessages = [user];
        setConversations((cs) => [
          { id: convId!, title: titleFrom(content), messages: baseMessages, updatedAt: Date.now() },
          ...cs,
        ]);
        setActiveId(convId);
      } else {
        baseMessages = [...active.messages, user];
        setConversations((cs) => cs.map((c) => (c.id === convId ? { ...c, messages: baseMessages, updatedAt: Date.now() } : c)));
      }

      if (model === filmModel || import.meta.env.VITE_OFFLINE_FILM === '1') {
        await run(convId!, baseMessages, model, depth, approvedModels);
        attachments.forEach(a => clearPendingFile(a.id));
        return;
      }
      // Immediately show a live assistant startup card so the UI NEVER sits blank while large MP4s upload.
      const resolvedAttachments: Attachment[] = [...attachments];
      const needsUpload = resolvedAttachments.some(
        (a) => a.uploadStatus !== 'uploaded' && (getUploadedResult(a.id) || getInflightUpload(a.id) || getPendingFile(a.id)),
      );
      let bootMsgId: string | null = null;
      if (needsUpload) {
        bootMsgId = uid();
        const firstPending = resolvedAttachments.find((a) => a.uploadStatus !== 'uploaded');
        const bootNarration = firstPending
          ? `Uploading ${firstPending.name}${firstPending.uploadProgress ? ` (${firstPending.uploadProgress}%)` : ''} to HINA Cloud…`
          : 'Loading attachments & preparing studio…';
        const bootMsg: Message = {
          id: bootMsgId,
          role: 'assistant',
          content: '',
          run: {
            id: uid(),
            model,
            depth,
            startedAt: Date.now(),
            status: 'running',
            events: [{ kind: 'stage', stage: 'understanding', detail: bootNarration, at: Date.now() }],
            chunks: 0,
          },
          agent: agentMode
            ? {
                plan: [],
                steps: [],
                artifacts: [],
                thinking: true,
                startedAt: Date.now(),
                live: { reasoning: '', narration: bootNarration, startedAt: Date.now(), chars: 0 },
              }
            : undefined,
          createdAt: Date.now(),
        };
        setConversations((cs) =>
          cs.map((c) => (c.id === convId ? { ...c, messages: [...baseMessages, bootMsg], updatedAt: Date.now() } : c)),
        );
      }

      const projectId = load<string>('hina.activeProjectId', 'default');
      for (let i = 0; i < resolvedAttachments.length; i++) {
        const att = resolvedAttachments[i];
        if (att.uploadStatus === 'uploaded') continue;

        const updateAtt = (patch: Partial<Attachment>) => {
          resolvedAttachments[i] = { ...resolvedAttachments[i], ...patch };
          patchMessage(convId!, userId, (m) => ({
            ...m,
            attachments: (m.attachments ?? []).map((item) => (item.id === att.id ? { ...item, ...patch } : item)),
          }));
          if (bootMsgId && patch.uploadProgress != null && patch.uploadStatus === 'uploading') {
            const label = `Uploading ${att.name} (${patch.uploadProgress}%) to HINA Cloud…`;
            patchMessage(convId!, bootMsgId, (m) => ({
              ...m,
              agent: m.agent && {
                ...m.agent,
                live: m.agent.live
                  ? { ...m.agent.live, narration: label }
                  : { reasoning: '', narration: label, startedAt: Date.now(), chars: 0 },
              },
            }));
          }
        };

        const alreadyUploaded = getUploadedResult(att.id);
        if (alreadyUploaded) {
          clearPendingFile(att.id);
          updateAtt({
            backendAssetId: alreadyUploaded.assetId,
            assetId: att.assetId || alreadyUploaded.assetId,
            url: alreadyUploaded.url,
            ...(alreadyUploaded.mime && alreadyUploaded.mime.includes('/') && !alreadyUploaded.mime.includes('octet-stream') && !att.type.includes('/') ? { type: alreadyUploaded.mime } : {}),
            text: att.text || alreadyUploaded.extractedPreview || undefined,
            uploadStatus: 'uploaded',
            uploadProgress: 100,
          });
          continue;
        }

        const inflight = getInflightUpload(att.id);
        const raw = getPendingFile(att.id);
        if (!inflight && !raw) continue;

        const unsub = subscribeAttachmentUpload(att.id, updateAtt);
        try {
          const uploaded = await (inflight ?? startEagerUpload(att.id, raw!, att.kind, { conversationId: convId ?? undefined, projectId }));
          clearPendingFile(att.id);
          updateAtt({
            backendAssetId: uploaded.assetId,
            assetId: att.assetId || uploaded.assetId,
            url: uploaded.url,
            ...(uploaded.mime && uploaded.mime.includes('/') && !uploaded.mime.includes('octet-stream') && !att.type.includes('/') ? { type: uploaded.mime } : {}),
            text: att.text || uploaded.extractedPreview || undefined,
            uploadStatus: 'uploaded',
            uploadProgress: 100,
          });
        } catch (err) {
          updateAtt({ uploadStatus: 'error', uploadError: (err as Error).message });
        } finally {
          unsub();
        }
      }

      // Honest failure gate: if attachments were provided and ALL failed to upload/process with no inline text,
      // do NOT run the Director and falsely mark the task "completed".
      const failedAtts = resolvedAttachments.filter((a) => a.uploadStatus === 'error' && !a.text);
      const usableAtts = resolvedAttachments.filter((a) => a.uploadStatus === 'uploaded' || !!a.text || !!a.dataUrl);
      if (resolvedAttachments.length > 0 && failedAtts.length > 0 && usableAtts.length === 0) {
        const assistantId = bootMsgId ?? uid();
        const reason = failedAtts.map((f) => `- ${f.name}: ${f.uploadError || 'upload failed'}`).join('\n');
        const failMsg: Message = {
          id: assistantId,
          role: 'assistant',
          content: `Could not process the attached file(s), so the task was **not** completed:\n${reason}\n\nRetry the upload or attach a readable file.`,
          run: {
            id: uid(),
            model,
            depth,
            startedAt: Date.now(),
            endedAt: Date.now(),
            status: 'error',
            events: [],
            chunks: 0,
          },
          createdAt: Date.now(),
        };
        setConversations((cs) =>
          cs.map((c) => (c.id === convId ? { ...c, messages: [...baseMessages.slice(0, -1), { ...user, attachments: resolvedAttachments }, failMsg], updatedAt: Date.now() } : c)),
        );
        return;
      }

      const partialWarning =
        failedAtts.length > 0 && usableAtts.length > 0
          ? `\n\n[ATTACHMENT WARNING — some files failed to upload and are NOT available]\n${failedAtts.map((f) => `- ${f.name}: ${f.uploadError || 'upload failed'}`).join('\n')}`
          : '';
      const finalUser: Message = { ...user, content: `${user.content}${partialWarning}`, attachments: resolvedAttachments };
      const finalHistory = [...baseMessages.slice(0, -1), finalUser];
      void run(convId!, finalHistory, model, depth, approvedModels, agentMode, visionModel);
    },
    [active, activeId, patchMessage, run],
  );

  const retry = useCallback(
    (assistantId: string, model: string, depth: Depth, approvedModels?: string[], visionModel: string | null = null) => {
      if (!active) return;
      const idx = active.messages.findIndex((m) => m.id === assistantId);
      if (idx < 1) return;
      const target = active.messages[idx];
      void run(active.id, active.messages.slice(0, idx), model, depth, approvedModels, !!target.agent, visionModel);
    },
    [active, run],
  );

  const branchFrom = useCallback(
    (messageId: string) => {
      if (!active) return;
      const idx = active.messages.findIndex((m) => m.id === messageId);
      if (idx < 0) return;
      const id = uid();
      setConversations((cs) => [
        { id, title: `${active.title} · branch`, messages: active.messages.slice(0, idx + 1), updatedAt: Date.now() },
        ...cs,
      ]);
      setActiveId(id);
    },
    [active],
  );

  const editAndResend = useCallback(
    (messageId: string, content: string, model: string, depth: Depth, approvedModels?: string[], agentMode = false, visionModel: string | null = null) => {
      if (!active) return;
      const idx = active.messages.findIndex((m) => m.id === messageId);
      if (idx < 0) return;
      const edited = { ...active.messages[idx], content, id: uid() };
      void run(active.id, [...active.messages.slice(0, idx), edited], model, depth, approvedModels, agentMode, visionModel);
    },
    [active, run],
  );

  const stop = useCallback(() => {
    const slot = activeId ? runsRef.current.get(activeId) : undefined;
    if (!slot) return;
    slot.paused = false;
    slot.resumeWaiters.splice(0).forEach((fn) => fn());
    if (slot.backendRunId) void cancelChatRun(slot.backendRunId);
    slot.ctrl.abort();
  }, [activeId]);

  const pause = useCallback(async () => {
    if (!activeId) return;
    const slot = runsRef.current.get(activeId);
    if (!slot) return;
    slot.paused = true;
    patchMessage(activeId, slot.msgId, (m) => ({
      ...m,
      run: m.run && {
        ...m.run,
        paused: true,
        events: [...m.run.events, { kind: 'stage', stage: 'executing', detail: 'Paused by user — click Resume or send a steer note', at: Date.now() }],
      },
    }));
    if (slot.backendRunId) await pauseChatRun(slot.backendRunId);
  }, [activeId, patchMessage]);

  const resume = useCallback(async () => {
    if (!activeId) return;
    const slot = runsRef.current.get(activeId);
    if (!slot) return;
    slot.paused = false;
    slot.resumeWaiters.splice(0).forEach((fn) => fn());
    patchMessage(activeId, slot.msgId, (m) => ({
      ...m,
      run: m.run && {
        ...m.run,
        paused: false,
        events: [...m.run.events, { kind: 'stage', stage: 'executing', detail: 'Resumed by user', at: Date.now() }],
      },
    }));
    if (slot.backendRunId) await resumeChatRun(slot.backendRunId);
  }, [activeId, patchMessage]);

  const steer = useCallback(async (text: string) => {
    const clean = text.trim();
    if (!clean || !activeId) return false;
    const slot = runsRef.current.get(activeId);
    if (!slot) return false;
    slot.steerQueue.push(clean);
    patchMessage(activeId, slot.msgId, (m) => ({
      ...m,
      run: m.run && {
        ...m.run,
        events: [...m.run.events, { kind: 'steer', detail: `Steer queued: ${clean.slice(0, 140)}`, at: Date.now() }],
      },
    }));
    if (slot.backendRunId) return steerChatRun(slot.backendRunId, clean);
    return true;
  }, [activeId, patchMessage]);

  const resolveApproval = useCallback(
    async (convId: string, msgId: string, approvalId: string, approved: boolean, argumentsHash?: string) => {
      const target = conversations.find((c) => c.id === convId)?.messages.find((m) => m.id === msgId);
      const rid = target?.run?.backendRunId || runsRef.current.get(convId)?.backendRunId;
      if (rid) {
        await approveChatRun(rid, { approvalId, argumentsHash, approved });
      }
      patchMessage(convId, msgId, (m) => ({
        ...m,
        run: m.run && {
          ...m.run,
          events: m.run.events.map((ev) =>
            ev.kind === 'approval' && ev.approval?.approvalId === approvalId
              ? { ...ev, approval: { ...ev.approval, resolved: approved ? 'approved' : 'denied' } }
              : ev,
          ),
        },
      }));
    },
    [conversations, patchMessage],
  );

  return {
    conversations,
    active,
    streamingId,
    streamingIds,
    select: setActiveId,
    newConversation: () => setActiveId(null),
    remove: (id: string) => {
      setConversations((cs) => cs.filter((c) => c.id !== id));
      if (id === activeId) setActiveId(null);
      void deleteBackendConversation(id);
    },
    rename: (id: string, title: string) => {
      setConversations((cs) => cs.map((c) => (c.id === id ? { ...c, title } : c)));
      void renameBackendConversation(id, title);
    },
    togglePin: (id: string) => setConversations((cs) => cs.map((c) => (c.id === id ? { ...c, pinned: !c.pinned } : c))),
    send,
    retry,
    branchFrom,
    editAndResend,
    stop,
    pause,
    resume,
    steer,
    resolveApproval,
  };
}

export type ConversationsApi = ReturnType<typeof useConversations>;
