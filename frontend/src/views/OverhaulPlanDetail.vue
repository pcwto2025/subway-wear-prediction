<template>
  <el-descriptions border>
    <el-descriptions-item label="计划编号">{{ plan.plan_code }}</el-descriptions-item>
    <el-descriptions-item label="列车">{{ plan.train_number }}</el-descriptions-item>
    <el-descriptions-item label="级别">{{ OverhaulUtils.getLevelLabel(plan.overhaul_level) }}</el-descriptions-item>
    <el-descriptions-item label="计划日期">{{ plan.planned_start_date }} 至 {{ plan.planned_end_date }}</el-descriptions-item>
    <el-descriptions-item label="说明">{{ plan.description || '—' }}</el-descriptions-item>
  </el-descriptions>
</template>
<script setup lang="ts">
import { OverhaulUtils, type OverhaulPlan } from '@/types/overhaul'
defineProps<{ plan: OverhaulPlan }>()
</script>
