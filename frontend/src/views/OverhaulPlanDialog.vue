<template>
  <el-dialog v-model="visible" :title="mode === 'edit' ? '编辑大修计划' : '创建大修计划'">
    <el-form label-width="100px" @submit.prevent="save">
      <el-form-item label="计划编号"><el-input v-model.trim="draft.plan_code" /></el-form-item>
      <el-form-item label="列车编号"><el-input v-model.trim="draft.train_number" /></el-form-item>
      <el-form-item label="大修级别"><el-select v-model="draft.overhaul_level">
        <el-option v-for="level in OverhaulLevel" :key="level" :value="level" :label="OverhaulUtils.getLevelLabel(level)" />
      </el-select></el-form-item>
      <el-form-item label="大修类型"><el-select v-model="draft.overhaul_type">
        <el-option v-for="type in OverhaulType" :key="type" :value="type" :label="OverhaulUtils.getTypeLabel(type)" />
      </el-select></el-form-item>
      <el-form-item label="开始日期"><el-date-picker v-model="draft.planned_start_date" value-format="YYYY-MM-DD" /></el-form-item>
      <el-form-item label="结束日期"><el-date-picker v-model="draft.planned_end_date" value-format="YYYY-MM-DD" /></el-form-item>
      <el-button native-type="submit" type="primary">保存</el-button>
    </el-form>
  </el-dialog>
</template>
<script setup lang="ts">
import { ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { OverhaulLevel, OverhaulStatus, OverhaulType, OverhaulUtils, type OverhaulPlan } from '@/types/overhaul'
const props = defineProps<{ plan: OverhaulPlan | null; mode: 'create' | 'edit' }>()
const visible = defineModel<boolean>({ required: true })
const emit = defineEmits<{ save: [plan: OverhaulPlan] }>()
function emptyPlan(): OverhaulPlan {
  return { plan_code: '', train_number: '', overhaul_level: OverhaulLevel.A1,
    overhaul_type: OverhaulType.SCHEDULED, status: OverhaulStatus.PLANNING,
    planned_start_date: '', planned_end_date: '' }
}
const draft = ref(emptyPlan())
watch(visible, open => {
  if (open) draft.value = props.plan ? { ...props.plan } : emptyPlan()
}, { immediate: true })
function save() {
  const p = draft.value
  if (!p.plan_code || !p.train_number || !p.planned_start_date || !p.planned_end_date || p.planned_end_date < p.planned_start_date) {
    ElMessage.warning('请填写编号，并确认结束日期不早于开始日期')
    return
  }
  emit('save', { ...p })
}
</script>
