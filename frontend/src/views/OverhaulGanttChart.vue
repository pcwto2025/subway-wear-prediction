<template>
  <el-empty v-if="!rows.length" description="暂无有效排期" />
  <div v-for="row in rows" :key="row.plan.id ?? row.plan.plan_code" class="schedule">
    <span>{{ row.plan.train_number }} · {{ row.plan.plan_code }}</span>
    <small>{{ row.plan.planned_start_date }} 至 {{ row.plan.planned_end_date }}</small>
    <div class="bar" :style="{ marginLeft: (row.start - start) * 100 / span + '%', width: (row.end - row.start) * 100 / span + '%' }" />
  </div>
</template>
<script setup lang="ts">
import { computed } from 'vue'
import type { OverhaulPlan } from '@/types/overhaul'
const props = defineProps<{ plans: OverhaulPlan[] }>()
const rows = computed(() => props.plans.map(plan => ({
  plan, start: Date.parse(plan.planned_start_date), end: Date.parse(plan.planned_end_date) + 86400000
})).filter(row => row.end > row.start))
const start = computed(() => Math.min(...rows.value.map(row => row.start)))
const span = computed(() => Math.max(...rows.value.map(row => row.end)) - start.value)
</script>
<style scoped>
.schedule { margin: 1rem 0; }
small { margin-left: 1rem; }
.bar { height: 0.75rem; background: var(--el-color-primary); }
</style>
