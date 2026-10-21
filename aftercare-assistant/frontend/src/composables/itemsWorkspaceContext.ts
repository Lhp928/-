import { inject, type InjectionKey } from 'vue'
import type { UseItemsWorkspaceReturn } from './useItemsWorkspace'

export const ItemsWorkspaceKey: InjectionKey<UseItemsWorkspaceReturn> =
  Symbol('items-workspace')

export function useItemsWorkspaceContext(): UseItemsWorkspaceReturn {
  const context = inject(ItemsWorkspaceKey)
  if (!context) {
    throw new Error(
      'useItemsWorkspaceContext must be used within an AppLayout provider',
    )
  }
  return context
}