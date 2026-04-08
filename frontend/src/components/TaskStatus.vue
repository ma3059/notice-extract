<template>
  <div>
    <div style="display:flex; gap:12px; align-items:center; flex-wrap:wrap;">
      <el-tag :type="tagType">{{ label }}</el-tag>
      <span v-if="meta" style="opacity:.7; font-size:12px;">
        创建：{{ meta.created_at }} ｜ 更新：{{ meta.updated_at }}
      </span>
    </div>

    <el-alert
      v-if="errorText"
      :title="errorTitle"
      type="error"
      :closable="false"
      show-icon
      style="margin-top:12px;"
    >
      <template #default>
        <div style="white-space:pre-wrap; word-break:break-word; line-height:1.6;">
          {{ errorText }}
        </div>
      </template>
    </el-alert>
  </div>
</template>

<script setup lang="ts">
import type { TaskMeta } from "../types";
import { computed } from "vue";

const props = defineProps<{ meta: TaskMeta | null }>();

const label = computed(() => {
  const s = props.meta?.status;
  if (!s) return "未知";

  switch (s) {
    case "created": return "已创建";
    case "parsing": return "解析中";
    case "parsed":
    case "parse_done": return "解析完成";
    case "parse_failed": return "解析失败";

    case "extracting": return "抽取中";
    case "extracted":
    case "extract_done": return "抽取完成";
    case "extract_failed": return "抽取失败";

    case "failed": return "失败";
    default: return s;
  }
});

const tagType = computed(() => {
  const s = props.meta?.status;
  if (!s) return "info";
  if (s.includes("failed") || s === "failed") return "danger";
  if (s.includes("extract") && (s.includes("done") || s === "extracted")) return "success";
  if (s.includes("parse") && (s.includes("done") || s === "parsed")) return "warning";
  if (s.endsWith("ing")) return "info";
  return "info";
});

const errorTitle = computed(() => {
  const stage = props.meta?.detail?.stage;
  if (stage === "extract") return "抽取失败原因";
  if (stage === "parse") return "解析失败原因";
  return "任务失败原因";
});

const errorText = computed(() => {
  const s = props.meta?.status;
  const detail = props.meta?.detail;
  if (!s || !detail) return "";

  if (!(s.includes("failed") || s === "failed")) return "";

  const err = detail?.error;
  if (!err) return "";

  if (typeof err === "string") return err;

  try {
    return JSON.stringify(err, null, 2);
  } catch {
    return String(err);
  }
});
</script>
