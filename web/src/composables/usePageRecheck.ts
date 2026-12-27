import { onBeforeUnmount, onMounted } from 'vue'

/** Re-open, restore from bfcache and window focus all require a fresh server decision. */
export function usePageRecheck(check: () => void | Promise<void>) {
  let queued = false
  let mounted = false
  function recheck() {
    if (document.visibilityState === 'hidden' || queued) return
    queued = true
    queueMicrotask(() => {
      queued = false
      if (mounted) void check()
    })
  }
  function restored(event: PageTransitionEvent) {
    if (event.persisted) recheck()
  }
  onMounted(() => {
    mounted = true
    document.addEventListener('visibilitychange', recheck)
    window.addEventListener('pageshow', restored)
    window.addEventListener('focus', recheck)
  })
  onBeforeUnmount(() => {
    mounted = false
    document.removeEventListener('visibilitychange', recheck)
    window.removeEventListener('pageshow', restored)
    window.removeEventListener('focus', recheck)
  })
}
