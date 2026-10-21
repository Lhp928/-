import { computed, onMounted, onScopeDispose, ref } from 'vue'
import { storeToRefs } from 'pinia'
import { useRoute, useRouter } from 'vue-router'
import type { Item, ItemFilter } from '@/types/item'
import { useItemsStore } from '@/stores/items'

function isItemFilter(value: string): value is ItemFilter {
  return value === 'all' || value === 'pending' || value === 'confirmed'
}

export type UseItemsWorkspaceReturn = ReturnType<typeof useItemsWorkspace>

export function useItemsWorkspace() {
  const route = useRoute()
  const router = useRouter()
  const store = useItemsStore()
  const { status: storeStatus, error: storeError, saving: storeSaving } = storeToRefs(store)

  const query = computed<string>(() => {
    const raw = route.query.q
    return typeof raw === 'string' ? raw.trim() : ''
  })

  const filter = computed<ItemFilter>(() => {
    const raw = route.query.filter
    return typeof raw === 'string' && isItemFilter(raw) ? raw : 'all'
  })

  // 复用 store.sortedItems（购买日期降序，null 置底，相同日期稳定）
  const items = computed<Item[]>(() => store.sortedItems)

  function matchesItem(item: Item, search: string, status: ItemFilter): boolean {
    const matchesSearch =
      search === '' ||
      item.name.toLowerCase().includes(search) ||
      item.merchant.toLowerCase().includes(search)
    const matchesStatus = status === 'all' || item.status === status
    return matchesSearch && matchesStatus
  }

  const filteredItems = computed<Item[]>(() => {
    const search = query.value.toLowerCase()
    return items.value.filter((item) => matchesItem(item, search, filter.value))
  })

  const counts = computed(() => ({
    all: store.counts.all,
    pending: store.counts.pending,
    confirmed: store.counts.confirmed,
  }))

  const selectedId = computed<string | null>(() => {
    const id = route.params.id
    return typeof id === 'string' ? id : null
  })

  const currentItem = computed<Item | undefined>(() => {
    if (selectedId.value !== null) {
      return store.getItemById(selectedId.value)
    }
    return filteredItems.value[0]
  })

  const notFound = computed<boolean>(() => {
    if (selectedId.value === null) return false
    return store.getItemById(selectedId.value) === undefined
  })

  // 列表高亮目标：合法选中项，或桌面预览的首个匹配项；非法 ID 时不高亮任何行。
  const highlightedId = computed<string | null>(() => {
    if (notFound.value || !currentItem.value) return null
    return currentItem.value.id
  })

  const isMobile = ref(
    typeof window !== 'undefined' &&
      window.matchMedia('(max-width: 690px)').matches,
  )

  let mediaQuery: MediaQueryList | null = null

  onMounted(() => {
    mediaQuery = window.matchMedia('(max-width: 690px)')
    const onMediaChange = (event: MediaQueryListEvent) => {
      isMobile.value = event.matches
    }
    isMobile.value = mediaQuery.matches
    mediaQuery.addEventListener('change', onMediaChange)
    onScopeDispose(() => mediaQuery?.removeEventListener('change', onMediaChange))
  })

  // 当存在显式选中项时，判断其在新筛选 + 新搜索词下是否仍可见；
  // 非法 ID 视为不匹配，触发回退到 /items。
  function currentStillMatches(status: ItemFilter, search: string): boolean {
    if (selectedId.value === null) return true
    const current = store.getItemById(selectedId.value)
    if (!current) return false
    return matchesItem(current, search, status)
  }

  function setQuery(value: string): void {
    const trimmed = value.trim()
    const nextQuery = { ...route.query }
    if (trimmed === '') {
      delete nextQuery.q
    } else {
      nextQuery.q = trimmed
    }

    if (!currentStillMatches(filter.value, trimmed.toLowerCase())) {
      void router.replace({ path: '/items', query: nextQuery })
      return
    }
    void router.replace({ query: nextQuery })
  }

  function setFilter(value: ItemFilter): void {
    const next = isItemFilter(value) ? value : 'all'
    const nextQuery = { ...route.query, filter: next }

    if (!currentStillMatches(next, query.value.toLowerCase())) {
      void router.replace({ path: '/items', query: nextQuery })
      return
    }
    void router.replace({ query: nextQuery })
  }

  function selectItem(id: string): void {
    void router.push({ name: 'item', params: { id }, query: { ...route.query } })
  }

  function clearSelection(): void {
    void router.replace({ path: '/items', query: { ...route.query } })
  }

  return {
    query,
    filter,
    items: filteredItems,
    filteredItems,
    allItems: items,
    counts,
    currentItem,
    selectedId,
    highlightedId,
    notFound,
    isMobile,
    storeStatus,
    storeError,
    storeSaving,
    retryInit: () => store.reload(),
    setQuery,
    setFilter,
    selectItem,
    clearSelection,
  }
}