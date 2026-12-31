export type Mode = 'chat' | 'motion' | 'cinema' | 'build' | 'canvas';

export type Stage = 'understanding' | 'planning' | 'executing' | 'inspecting' | 'refining' | 'completed';

export type AttachmentKind = 'audio' | 'image' | 'video' | 'pdf' | 'file';

export type AssetRole = 'reference' | 'footage' | 'soundtrack' | 'image' | 'logo';

export interface Attachment {
  id: string;
  name: string;
  type: string;
  size: number;
  kind?: AttachmentKind;
  assetId?: string;
  backendAssetId?: string;
  url?: string;
  dataUrl?: string;
  text?: string;
  role?: AssetRole;
  roleGuessed?: boolean;
  media?: { duration?: number; width?: number; height?: number; audio?: boolean };
  progress?: number;
  error?: string;
  uploadStatus?: 'local' | 'uploading' | 'uploaded' | 'error';
  uploadProgress?: number;
  uploadError?: string;
}

export interface PlanStepItem {
  id: string;
  title: string;
  status: 'pending' | 'in_progress' | 'done' | 'failed';
  note?: string;
}

export interface ToolEventData {
  name: string;
  status: 'started' | 'output' | 'completed' | 'failed';
  durationMs?: number;
  summary?: string;
  argsPreview?: string;
  output?: string;
  evidence?: string;
}

export interface RenderProgressData {
  jobId: string;
  frame: number;
  totalFrames: number;
  fps: number;
  etaSec?: number | null;
  stage: string;
  pct?: number | null;
  thumb?: string;
}

export interface InspectCheckItem {
  name: string;
  ok: boolean;
  value?: unknown;
  expected?: unknown;
}

export interface CritiqueIssue {
  severity?: string;
  timecode?: string;
  element?: string;
  fix?: string;
}

export interface CritiqueData {
  round: number;
  score?: number;
  issues?: CritiqueIssue[];
}

export interface RepairData {
  round: number;
  maxRounds: number;
  action: string;
}

export interface LedgerClaimData {
  text: string;
  label: 'VERIFIED' | 'DERIVED' | 'IMAGINED';
  evidenceRef?: string;
}

export interface ArtifactRecord {
  artifactId: string;
  kind: string;
  version: number;
  url: string;
  previewUrl?: string;
  meta?: Record<string, unknown>;
}

export interface ApprovalData {
  approvalId: string;
  action: string;
  risk: string;
  details: string;
  costEstimate?: string;
  argumentsHash?: string;
  resolved?: 'approved' | 'denied';
}

export interface FallbackData {
  from: string;
  to: string;
  reason: string;
}

export interface FileChangeData {
  path: string;
  diff: string;
  additions: number;
  deletions: number;
}

export interface RunEvent {
  kind:
    | 'stage'
    | 'plan'
    | 'usage'
    | 'error'
    | 'partial'
    | 'cancelled'
    | 'tool'
    | 'render'
    | 'inspect'
    | 'critique'
    | 'repair'
    | 'ledger'
    | 'artifact'
    | 'approval'
    | 'fallback'
    | 'steer'
    | 'paused'
    | 'resumed'
    | 'file';
  stage?: Stage;
  detail?: string;
  steps?: string[];
  planItems?: PlanStepItem[];
  input?: number;
  output?: number;
  seq?: number;
  stepId?: string;
  tool?: ToolEventData;
  render?: RenderProgressData;
  checks?: InspectCheckItem[];
  critique?: CritiqueData;
  repair?: RepairData;
  claim?: LedgerClaimData;
  artifact?: ArtifactRecord;
  approval?: ApprovalData;
  fallback?: FallbackData;
  fileChange?: FileChangeData;
  at: number;
}

export type RunStatus = 'running' | 'completed' | 'error' | 'cancelled' | 'partial';

export interface Run {
  id: string;
  backendRunId?: string;
  lastSeq?: number;
  paused?: boolean;
  model: string;
  lite?: boolean;
  unapproved?: boolean;
  depth: Depth;
  startedAt: number;
  endedAt?: number;
  status: RunStatus;
  events: RunEvent[];
  artifacts?: ArtifactRecord[];
  fallbackUsed?: FallbackData;
  chunks: number;
  thinking?: string;
  thinkingKind?: 'summary' | 'narration';
  thinkStart?: number;
  thinkEnd?: number;
}

export type ToolName =
  | 'edit_video'
  | 'motion_video'
  | 'motion_title'
  | 'storyboard'
  | 'build_page'
  | 'code_project'
  | 'list_resources'
  | 'read_resource'
  | 'read_archive_file'
  | 'list_skills'
  | 'activate_skill'
  | 'save_memory'
  | 'recall_memory'
  | 'schedule_autopilot'
  | 'computer_files'
  | 'computer_read'
  | 'computer_write'
  | 'computer_edit'
  | 'computer_grep'
  | 'computer_exec'
  | 'mcp_status'
  | 'mcp_call_tool'
  | 'browser_task'
  | 'browser_task_status'
  | 'scaffold_fullstack_app'
  | 'scaffold_playable_game'
  | 'verify_project_build'
  | 'export_zip'
  | 'analyze_video_deep'
  | 'deploy_preview'
  | 'review'
  | 'web_search'
  | 'read_url'
  | 'recall';

export interface WebSource {
  title: string;
  url: string;
}

export type ArtifactKind = 'video' | 'motion' | 'storyboard' | 'page' | 'project';

export interface ToolLog {
  label: string;
  status: 'running' | 'done' | 'error' | 'warn';
  detail?: string;
  progress?: number;
}

export interface ToolFileDiff {
  action: 'read' | 'created' | 'edited' | 'ran' | 'built';
  path: string;
  added?: number;
  removed?: number;
}

export interface ToolCall {
  id: string;
  tool: ToolName;
  label: string;
  status: 'running' | 'done' | 'error';
  summary?: string;
  artifactId?: string;
  startedAt: number;
  endedAt?: number;
  chars?: number;
  sources?: WebSource[];
  model?: string;
  log?: ToolLog[];
  fileDiff?: ToolFileDiff;
}

export interface AgentStep {
  id: string;
  thought: string;
  calls: ToolCall[];
  reasoning?: string;
  thinkMs?: number;
}

export interface Artifact {
  id: string;
  kind: ArtifactKind;
  title: string;
  version: number;
  data: unknown;
  score?: number;
  fixes?: string[];
}

export type SkillLifecycleStage =
  | 'DISCOVERED'
  | 'LOADED'
  | 'SUPPLIED_TO_MODEL'
  | 'EXECUTED'
  | 'VERIFIED'
  | 'FAILED';

export interface SkillUseReceipt {
  id: string;
  name: string;
  scope: string;
  version?: number;
  stage?: SkillLifecycleStage;
}

export interface AcceptanceCheck {
  label: string;
  passed: boolean;
  detail?: string;
}

export interface AgentRun {
  plan: { title: string; done: boolean; status?: 'pending' | 'in_progress' | 'done' | 'failed' }[];
  steps: AgentStep[];
  artifacts: Artifact[];
  acceptance?: AcceptanceCheck[];
  skillsUsed?: SkillUseReceipt[];
  thinking: boolean;
  live?: { reasoning: string; narration: string; startedAt: number; chars: number };
  startedAt?: number;
  endedAt?: number;
}

export interface Message {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  attachments?: Attachment[];
  run?: Run;
  agent?: AgentRun;
  createdAt: number;
}

export interface Conversation {
  id: string;
  title: string;
  projectId?: string;
  messages: Message[];
  updatedAt: number;
  pinned?: boolean;
  backendSynced?: boolean;
  messagesLoaded?: boolean;
}

export type Depth = 'fast' | 'balanced' | 'deep' | 'ultra' | 'max' | 'persistent';

export const uid = () => Math.random().toString(36).slice(2, 10) + Date.now().toString(36).slice(-4);
