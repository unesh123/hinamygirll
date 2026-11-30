import type { ComponentProps } from 'react';
import type { AvatarPresence as Presence } from '../../components/ui/AvatarPresence';
import { lazyWithRetry, SafeLazyPanel } from '../../lib/lazyWithRetry';

const PresenceCanvas = lazyWithRetry(() => import('../../components/ui/AvatarPresence').then(module => ({ default: module.AvatarPresence })));

export function LazyAvatarPresence(props: ComponentProps<typeof Presence>) {
  return (
    <SafeLazyPanel label="3D Companion" fallback={<div role="status">Loading companion…</div>}>
      <PresenceCanvas {...props} />
    </SafeLazyPanel>
  );
}
