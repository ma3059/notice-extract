<template>
  <el-dialog v-model="visible" width="70%" :title="title" destroy-on-close>
    <div v-if="loading">
      <el-skeleton :rows="6" animated />
    </div>

    <div v-else>
      <div v-if="evidence.length === 0" style="opacity:.7;">
        没有找到证据（可能该字段为 null，或候选片段未命中）。
      </div>

      <div v-for="(ev, idx) in evidence" :key="idx" style="margin-bottom:14px;">
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item label="字段">{{ ev.field }}</el-descriptions-item>
          <el-descriptions-item label="来源">{{ ev.source }}</el-descriptions-item>
          <el-descriptions-item label="行号">{{ ev.start_line }} - {{ ev.end_line }}</el-descriptions-item>
          <el-descriptions-item label="块ID">{{ ev.block_id || "-" }}</el-descriptions-item>
        </el-descriptions>

        <div style="display:flex; gap:8px; margin-top:8px;">
          <el-button size="small" @click="copy(ev.snippet)">复制片段</el-button>
          <el-button size="small" type="primary" plain @click="toggle(idx)">
            {{ expanded[idx] ? "收起" : "展开" }}
          </el-button>
        </div>

        <el-input
          :model-value="expanded[idx] ? ev.snippet : short(ev.snippet)"
          type="textarea"
          :rows="10"
          readonly
          style="margin-top:8px; font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, 'Courier New', monospace;"
        />
      </div>
    </div>

    <template #footer>
      <el-button @click="visible=false">关闭</el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { ref, watch } from "vue";
import type { EvidenceItem } from "../types";
import { ElMessage } from "element-plus";

const props = defineProps<{
  modelValue: boolean;
  title: string;
  loading: boolean;
  evidence: EvidenceItem[];
}>();
const emit = defineEmits(["update:modelValue"]);

const visible = ref(props.modelValue);
const expanded = ref<Record<number, boolean>>({});

watch(() => props.modelValue, (v) => (visible.value = v));
watch(() => visible.value, (v) => emit("update:modelValue", v));

// 每次 evidence 变更，重置展开状态
watch(
  () => props.evidence,
  () => {
    expanded.value = {};
  }
);

function toggle(idx: number) {
  expanded.value[idx] = !expanded.value[idx];
}

function short(s: string) {
  if (!s) return "";
  const max = 600;
  if (s.length <= max) return s;
  return s.slice(0, max) + "\n...\n(已截断，点“展开”查看完整内容)";
}

async function copy(text: string) {
  try {
    await navigator.clipboard.writeText(text || "");
    ElMessage.success("已复制");
  } catch {
    ElMessage.warning("复制失败（浏览器权限限制）");
  }
}
</script>