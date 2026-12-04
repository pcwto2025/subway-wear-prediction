<template>
  <el-calendar>
    <template #date-cell="{ data }">
      <span>{{ data.day.slice(-2) }}</span>
      <button v-for="plan in plans.filter(p => p.planned_start_date <= data.day && data.day <= p.planned_end_date)"
        :key="plan.id ?? plan.plan_code" @click.stop="$emit('plan-click', plan)">{{ plan.train_number }}</button>
    </template>
  </el-calendar>
</template>
<script setup lang="ts">
import type { OverhaulPlan } from '@/types/overhaul'
defineProps<{ plans: OverhaulPlan[] }>()
defineEmits<{ 'plan-click': [plan: OverhaulPlan] }>()
</script>
