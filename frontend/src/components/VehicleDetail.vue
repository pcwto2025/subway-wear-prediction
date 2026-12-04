<template>
  <el-descriptions :column="2" border>
    <el-descriptions-item label="列车编号">{{ vehicle.trainNumber }}</el-descriptions-item>
    <el-descriptions-item label="编组">{{ vehicle.formation.formationType }}</el-descriptions-item>
    <el-descriptions-item label="运营线路">{{ vehicle.line }}</el-descriptions-item>
    <el-descriptions-item label="累计里程">{{ vehicle.totalMileage.toLocaleString() }} km</el-descriptions-item>
  </el-descriptions>
  <el-table :data="vehicle.formation.carriages">
    <el-table-column prop="position" label="位置" />
    <el-table-column prop="carriageNumber" label="车厢号" />
    <el-table-column prop="carriageType" label="车型" />
  </el-table>
</template>
<script setup lang="ts">
import type { Vehicle } from '@/types/vehicle'
defineProps<{ vehicle: Vehicle }>()
</script>
