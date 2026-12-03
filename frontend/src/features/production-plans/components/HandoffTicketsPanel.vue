<script setup lang="ts">
import { ref } from 'vue'
import { useAuthStore } from '@/stores/auth'
import HandoffTicketCard from './HandoffTicketCard.vue'

defineProps<{ departmentCode?: string }>()
const emit = defineEmits<{ changed: [] }>()
const auth = useAuthStore()
const pending = ref<InstanceType<typeof HandoffTicketCard>>()
const history = ref<InstanceType<typeof HandoffTicketCard>>()
function refresh() { pending.value?.refresh(); history.value?.refresh() }
function changed() { emit('changed'); refresh() }
defineExpose({ refresh })
</script>

<template>
  <div class="handoff-cards">
    <HandoffTicketCard v-if="auth.hasPermission('handoff:view')" ref="pending" :department-code="departmentCode" @changed="changed" />
    <HandoffTicketCard v-if="auth.hasPermission('handoff:history')" ref="history" :department-code="departmentCode" history />
  </div>
</template>

<style scoped>
.handoff-cards { display: grid; grid-template-columns: minmax(0, 1fr); gap: 24px; min-width: 0; }
</style>
