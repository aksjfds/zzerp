import { ref } from 'vue'

export type TableQuery = { search?: string; time_field?: string; time_order?: 'asc' | 'desc' }
export function useTableTimeSort(_reload: () => void) {
  const timeQuery = ref<TableQuery>({})
  function onTimeSort(event: { prop?: string; order: 'ascending' | 'descending' | null }) {
    timeQuery.value = { time_field: event.order ? event.prop?.split('.').at(-1) : undefined, time_order: event.order === 'descending' ? 'desc' : 'asc' }
  }
  return { timeQuery, onTimeSort }
}
