<template>
  <el-dialog v-model="visible" width="80%" :title="title" destroy-on-close>
    <el-input
      v-model="content"
      type="textarea"
      :rows="22"
      readonly
      style="font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, 'Liberation Mono', 'Courier New', monospace;"
    />
    <template #footer>
      <el-button @click="visible=false">关闭</el-button>
      <el-button type="primary" @click="copy">复制</el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { ref, watch } from "vue";
import { ElMessage } from "element-plus";

const props = defineProps<{
  modelValue: boolean;
  title: string;
  content: string;
}>();
const emit = defineEmits(["update:modelValue", "copy"]);

const visible = ref(props.modelValue);
const content = ref(props.content);

watch(() => props.modelValue, (v) => (visible.value = v));
watch(() => visible.value, (v) => emit("update:modelValue", v));
watch(() => props.content, (v) => (content.value = v));

async function copy() {
  await navigator.clipboard.writeText(content.value || "");
  ElMessage.success("已复制");
}
</script>
