<template>
  <el-descriptions border>
    <el-descriptions-item label="计划开始年份">{{ year }}</el-descriptions-item>
    <el-descriptions-item label="计划数">{{ annual.length }}</el-descriptions-item>
    <el-descriptions-item label="已完成">{{ annual.filter(p => p.status === OverhaulStatus.COMPLETED).length }}</el-descriptions-item>
  </el-descriptions>
</template>
<script setup lang="ts">
import { computed } from 'vue'
import { OverhaulStatus, type OverhaulPlan } from '@/types/overhaul'
const props = defineProps<{ year: number; plans: OverhaulPlan[] }>()
const annual = computed(() => props.plans.filter(p => p.planned_start_date.startsWith(props.year + '-')))
</script>
