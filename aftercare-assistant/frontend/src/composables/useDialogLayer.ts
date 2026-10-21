// 共用弹层管理：焦点 trap、inert、滚动锁及清理
//
// 从 ItemFormDialog / EvidenceUploadDialog / ImagePreviewDialog 提取的共同逻辑。
// 不含 Teleport、v-if 或样式——那些由调用方组件管理。

import { onUnmounted } from 'vue'
import type { Ref } from 'vue'
import { nextTick } from 'vue'

export interface DialogLayerOptions {
  open: Ref<boolean>
  containerRef: Ref<HTMLElement | null>
  /** ESC 或遮罩点击时调用 */
  onEscape?: () => void
  /** 弹窗打开后聚焦的元素（nextTick 后调用） */
  initialFocus?: () => HTMLElement | null
  /** 额外的 keydown 处理（在 Tab trap 之前调用，返回 true 表示已处理） */
  preKeydown?: (event: KeyboardEvent) => boolean
}

export function useDialogLayer(options: DialogLayerOptions) {
  const { open, containerRef, onEscape, initialFocus, preKeydown } = options

  let active = false
  let previouslyFocused: HTMLElement | null = null
  let restoreBackground: (() => void) | null = null

  function onKeydown(event: KeyboardEvent): void {
    if (!open.value) return
    if (event.key === 'Escape') {
      event.preventDefault()
      onEscape?.()
      return
    }
    if (preKeydown?.(event)) return
    if (event.key !== 'Tab') return
    const container = containerRef.value
    if (!container) return
    const nodes = Array.from(container.querySelectorAll<HTMLElement>(
      'a[href],button,input,select,textarea,[tabindex]',
    )).filter(el =>
      el.tabIndex >= 0 &&
      !el.matches(':disabled') &&
      !el.closest('[inert]') &&
      el.getClientRects().length > 0 &&
      getComputedStyle(el).visibility !== 'hidden',
    )
    const first = nodes[0]
    const last = nodes[nodes.length - 1]
    if (!first || !last) {
      event.preventDefault()
      container.focus()
    } else if (
      !container.contains(document.activeElement) ||
      (event.shiftKey && document.activeElement === first) ||
      (!event.shiftKey && document.activeElement === last)
    ) {
      event.preventDefault()
      if (event.shiftKey) last.focus()
      else first.focus()
    }
  }

  function activate(): void {
    if (active) return
    active = true
    previouslyFocused = document.activeElement instanceof HTMLElement ? document.activeElement : null
    const root = document.getElementById('app')
    const wasInert = root?.inert ?? false
    const overflow = document.body.style.overflow
    if (root) root.inert = true
    document.body.style.overflow = 'hidden'
    restoreBackground = () => {
      if (root) root.inert = wasInert
      document.body.style.overflow = overflow
    }
    document.addEventListener('keydown', onKeydown)
    void nextTick(() => {
      if (open.value) {
        const target = initialFocus?.() ?? null
        target?.focus()
      }
    })
  }

  function deactivate(): void {
    // Closed dialogs can receive item changes; only an active layer restores focus.
    if (!active) return
    active = false
    restoreBackground?.()
    restoreBackground = null
    document.removeEventListener('keydown', onKeydown)
    const target = previouslyFocused
    previouslyFocused = null
    void nextTick(() => {
      if (open.value) return
      if (target?.isConnected && !target.closest('[inert]') && target.getClientRects().length > 0) {
        target.focus()
      } else {
        // 视口/路由切换可能隐藏原触发按钮，回到可见的主区操作。
        const fallback = Array.from(document.querySelectorAll<HTMLElement>('#app button:not(:disabled)'))
          .find(el => !el.closest('[inert]') && el.getClientRects().length > 0)
        fallback?.focus()
      }
    })
  }

  function cleanup(): void {
    active = false
    restoreBackground?.()
    restoreBackground = null
    document.removeEventListener('keydown', onKeydown)
  }

  onUnmounted(cleanup)

  return { onKeydown, activate, deactivate, cleanup }
}