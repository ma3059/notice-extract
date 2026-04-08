<template>
  <div class="task-page">
    <el-card class="main-card">
      <template #header>
        <div class="page-header">
          <div class="page-title">任务：{{ taskId }}</div>
          <el-button type="primary" plain @click="backHome">返回上传页</el-button>
        </div>
      </template>

      <div class="top-grid">
        <section class="section-block">
          <div class="section-title">任务状态</div>
          <TaskStatus :meta="meta" />

          <div class="action-row">
            <el-button :loading="refreshing" @click="refreshAll">刷新状态/文件</el-button>
            <el-button
              type="success"
              :loading="extracting"
              @click="startExtract(false)"
              :disabled="!canStartExtract"
            >
              开始抽取
            </el-button>
            <el-button
              type="warning"
              plain
              :loading="extracting"
              @click="startExtract(true)"
              :disabled="meta?.status === 'parsing' || meta?.status === 'extracting'"
            >
              强制重跑抽取
            </el-button>
          </div>
        </section>

        <section class="section-block">
          <div class="section-title">任务进度</div>

          <div class="progress-panel" :class="{ idle: !showTaskProgressPanel }">
            <template v-if="showTaskProgressPanel">
              <div class="panel-title">{{ progressTitle }}</div>

              <div class="spinner-wrap">
                <div class="spinner-ring"></div>
                <div class="spinner-core">{{ progressCoreText }}</div>
              </div>

              <div class="stage-line">
                <span class="stage-label">{{ progressStageText }}</span>
                <span class="stage-desc">{{ progressStepText }}</span>
              </div>

              <el-progress
                :percentage="progressPercent"
                :stroke-width="16"
                :show-text="true"
              />

              <div class="eta-row">
                <div class="eta-item">
                  <span class="eta-k">{{ progressObjectLabel }}</span>
                  <span class="eta-v file-v">{{ progressObjectValue }}</span>
                </div>
                <div class="eta-item">
                  <span class="eta-k">预计剩余</span>
                  <span class="eta-v">{{ formatSeconds(progressEtaSeconds) }}</span>
                </div>
              </div>

              <div class="subtext">
                {{ progressMessage }}
              </div>
            </template>

            <template v-else>
              <div class="panel-empty">
                <div class="panel-empty-icon">⏳</div>
                <div class="panel-empty-title">等待任务执行</div>
                <div class="panel-empty-desc">
                  解析或抽取进行中时，这里会显示后端返回的真实进度、当前阶段和预计剩余时间。
                </div>
              </div>
            </template>
          </div>
        </section>
      </div>

      <section class="section-block">
        <div class="section-title">文件浏览</div>

        <div v-if="files" class="file-browser-wrap">
          <el-collapse accordion>
            <el-collapse-item :title="folderLabel('parsed')" name="parsed">
              <div v-for="p in files.files.parsed" :key="p" class="file-row">
                <span class="file-path">{{ p }}</span>
                <el-button size="small" @click="openFile(p)">查看</el-button>
              </div>
            </el-collapse-item>

            <el-collapse-item :title="folderLabel('candidates')" name="candidates">
              <div v-for="p in files.files.candidates" :key="p" class="file-row">
                <span class="file-path">{{ p }}</span>
                <el-button size="small" @click="openFile(p)">查看</el-button>
              </div>
            </el-collapse-item>

            <el-collapse-item :title="folderLabel('result')" name="result">
              <div v-for="p in files.files.result" :key="p" class="file-row">
                <span class="file-path">{{ p }}</span>
                <el-button size="small" @click="openFile(p)">查看</el-button>
              </div>
            </el-collapse-item>

            <el-collapse-item :title="folderLabel('logs')" name="logs">
              <div v-for="p in files.files.logs" :key="p" class="file-row">
                <span class="file-path">{{ p }}</span>
                <el-button size="small" @click="openFile(p)">查看</el-button>
              </div>
            </el-collapse-item>
          </el-collapse>
        </div>

        <div v-else class="empty-text">点击“刷新状态/文件”加载文件列表</div>
      </section>

      <section class="section-block">
        <div class="section-title">抽取结果</div>

        <div v-if="items.length" class="result-table-scroll">
          <el-table
            :data="items"
            border
            class="result-table"
            style="width: max-content; min-width: 100%;"
            :span-method="tableSpanMethod"
          >
            <el-table-column prop="类型" label="类型" width="90">
              <template #default="{ row }">{{ fmt(row.类型) }}</template>
            </el-table-column>

            <el-table-column prop="质量层次" label="质量层次" width="100">
              <template #default="{ row }">{{ fmt(row.质量层次) }}</template>
            </el-table-column>

            <el-table-column prop="品种名称" label="品种名称" min-width="220" show-overflow-tooltip>
              <template #default="{ row }">{{ fmt(row.品种名称) }}</template>
            </el-table-column>

            <el-table-column prop="规格" label="规格" min-width="170" show-overflow-tooltip>
              <template #default="{ row }">{{ fmt(row.规格) }}</template>
            </el-table-column>

            <el-table-column prop="型号" label="型号" min-width="150" show-overflow-tooltip>
              <template #default="{ row }">{{ fmt(row.型号) }}</template>
            </el-table-column>

            <el-table-column prop="计量单位" label="计量单位" width="100">
              <template #default="{ row }">{{ fmt(row.计量单位) }}</template>
            </el-table-column>

            <el-table-column prop="生产厂家" label="生产厂家" min-width="180" show-overflow-tooltip>
              <template #default="{ row }">{{ fmt(row.生产厂家) }}</template>
            </el-table-column>

            <el-table-column prop="中标企业" label="中标企业" min-width="200" show-overflow-tooltip>
              <template #default="{ row }">{{ fmt(row.中标企业) }}</template>
            </el-table-column>

            <el-table-column prop="数量" label="数量" width="100" align="center">
              <template #default="{ row }">{{ fmtNum(row.数量) }}</template>
            </el-table-column>

            <el-table-column prop="单价" label="单价" width="110" align="center">
              <template #default="{ row }">{{ fmtNum(row.单价) }}</template>
            </el-table-column>

            <el-table-column prop="总金额" label="总金额" width="120" align="center">
              <template #default="{ row }">{{ fmtNum(row.总金额) }}</template>
            </el-table-column>

            <el-table-column
              prop="包总价"
              label="包总价"
              width="120"
              align="center"
              class-name="pkg-total-col"
            >
              <template #default="{ $index }">
                <div v-if="$index === 0" class="pkg-total-merged">
                  {{ fmtNum(mergedPackageTotal) }}
                </div>
              </template>
            </el-table-column>

            <el-table-column prop="货币类型" label="货币类型" width="120" align="center">
              <template #default="{ row }">{{ fmt(row.货币类型) }}</template>
            </el-table-column>

            <el-table-column prop="质保期" label="质保期" width="120" show-overflow-tooltip>
              <template #default="{ row }">{{ fmt(row.质保期) }}</template>
            </el-table-column>

            <el-table-column prop="价格备注" label="价格备注" min-width="140" show-overflow-tooltip>
              <template #default="{ row }">{{ fmt(row.价格备注) }}</template>
            </el-table-column>

            <el-table-column label="校验" width="90" align="center">
              <template #default="{ row }">
                <el-tag v-if="row.checks?.amount_check === 'pass'" type="success">✅</el-tag>
                <el-tag v-else-if="row.checks?.amount_check === 'fail'" type="danger">❌</el-tag>
                <el-tag v-else type="info">—</el-tag>
              </template>
            </el-table-column>

            <el-table-column label="证据" width="180" fixed="right">
              <template #default="{ $index }">
                <div class="evidence-cell">
                  <el-select v-model="evidenceField" size="small" style="width: 100px;">
                    <el-option v-for="f in evidenceFields" :key="f" :label="f" :value="f" />
                  </el-select>
                  <el-button size="small" @click="openEvidence($index, evidenceField)">
                    查看
                  </el-button>
                </div>
              </template>
            </el-table-column>
          </el-table>
        </div>

        <div v-else class="empty-text">
          暂无结果：请先完成抽取，或查看 result/response.json
        </div>
      </section>
    </el-card>
  </div>

  <FileViewer v-model="fileViewerOpen" :title="fileTitle" :content="fileContent" />
  <EvidenceViewer
    v-model="evidenceOpen"
    :title="evidenceTitle"
    :loading="evidenceLoading"
    :evidence="evidenceList"
  />
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessage } from "element-plus";
import TaskStatus from "../components/TaskStatus.vue";
import FileViewer from "../components/FileViewer.vue";
import EvidenceViewer from "../components/EvidenceViewer.vue";
import { apiGetTask, apiListFiles, apiReadFile, apiExtract, apiEvidence } from "../api/task";
import type { TaskMeta, ItemSchema, TaskFilesResponse, EvidenceItem } from "../types";

const route = useRoute();
const router = useRouter();
const taskId = computed(() => String(route.params.taskId || ""));

const meta = ref<TaskMeta | null>(null);
const items = ref<ItemSchema[]>([]);
const files = ref<TaskFilesResponse | null>(null);

const refreshing = ref(false);
const extracting = ref(false);

const fileViewerOpen = ref(false);
const fileTitle = ref("");
const fileContent = ref("");

const evidenceOpen = ref(false);
const evidenceTitle = ref("");
const evidenceLoading = ref(false);
const evidenceList = ref<EvidenceItem[]>([]);

const evidenceFields = [
  "类型", "质量层次", "品种名称", "规格", "型号", "计量单位", "生产厂家", "中标企业",
  "数量", "单价", "总金额", "包总价", "货币类型", "质保期", "价格备注"
];
const evidenceField = ref<string>("品种名称");

let pollTimer: any = null;

const canStartExtract = computed(() => {
  const s = meta.value?.status;
  return !["failed", "parsing", "extracting"].includes(String(s));
});

const showTaskProgressPanel = computed(() => {
  const s = meta.value?.status;
  return s === "parsing" || s === "extracting";
});

const progressPercent = computed(() => Number(meta.value?.detail?.progress ?? 0));

const progressTitle = computed(() => {
  const s = meta.value?.status;
  if (s === "parsing") return "正在解析文件";
  if (s === "extracting") return "正在执行抽取";
  return "等待任务执行";
});

const progressCoreText = computed(() => {
  const s = meta.value?.status;
  if (s === "parsing") return "解析中";
  if (s === "extracting") return "抽取中";
  return "等待中";
});

const progressStageText = computed(() => {
  return String(meta.value?.detail?.stage_text || "处理中");
});

const progressStepText = computed(() => {
  const d = meta.value?.detail;
  const cur = d?.current_step ?? 0;
  const total = d?.total_steps ?? 0;
  return total > 0 ? `第 ${cur}/${total} 步` : "";
});

const progressEtaSeconds = computed(() => Number(meta.value?.detail?.eta_seconds ?? 0));

const progressObjectLabel = computed(() => {
  if (meta.value?.status === "parsing") return "当前文件";
  if (meta.value?.status === "extracting") return "当前分组";
  return "当前对象";
});

const progressObjectValue = computed(() => {
  if (meta.value?.status === "parsing") {
    return String(meta.value?.detail?.current_file || "—");
  }
  if (meta.value?.status === "extracting") {
    return String(meta.value?.detail?.current_group || meta.value?.detail?.current_file || "—");
  }
  return "—";
});

const progressMessage = computed(() => {
  return String(meta.value?.detail?.message || "正在处理中，请稍候...");
});

/**
 * 前端统一计算“包总价”
 * 优先使用后端已经给出的非空包总价；
 * 如果后端没给，则前端用 Σ(数量 × 单价) 兜底。
 */
const mergedPackageTotal = computed(() => {
  const rows = items.value || [];
  if (!rows.length) return null;

  for (const row of rows) {
    const v = toNumber(row?.包总价);
    if (v !== null) return normalizeNumber(v);
  }

  let total = 0;
  let used = 0;
  for (const row of rows) {
    const qty = toNumber(row?.数量);
    const price = toNumber(row?.单价);
    if (qty === null || price === null) continue;
    total += qty * price;
    used += 1;
  }

  if (!used) return null;
  return normalizeNumber(total);
});

function toNumber(v: any): number | null {
  if (v === null || v === undefined || v === "") return null;
  const n = Number(String(v).replace(/,/g, "").trim());
  return Number.isFinite(n) ? n : null;
}

function normalizeNumber(v: number): number | string {
  return Number.isInteger(v) ? v : Number(v.toFixed(2));
}

/**
 * 关键：合并“包总价”这一列的所有数据行
 * - 第一行：rowspan = items.length
 * - 其他行：隐藏
 */
function tableSpanMethod({
  rowIndex,
  column
}: {
  row: any;
  column: any;
  rowIndex: number;
  columnIndex: number;
}) {
  if (column?.property === "包总价") {
    if (!items.value.length) return [1, 1];
    if (rowIndex === 0) return [items.value.length, 1];
    return [0, 0];
  }
  return [1, 1];
}

function backHome() {
  router.push("/");
}

function fmt(v: any) {
  if (v === null || v === undefined || String(v).trim() === "") return "—";
  return String(v);
}

function fmtNum(v: any) {
  if (v === null || v === undefined || v === "") return "—";
  return String(v);
}

function folderLabel(name: string) {
  const map: Record<string, string> = {
    parsed: "解析结果",
    candidates: "候选片段",
    result: "抽取结果",
    logs: "运行日志"
  };
  return map[name] || name;
}

function formatSeconds(sec: number) {
  if (!sec || sec <= 0) return "—";
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  if (m <= 0) return `${s}秒`;
  return `${m}分${s}秒`;
}

async function loadResultItems() {
  try {
    const resp = await apiReadFile(taskId.value, "result/response.json");
    const obj = JSON.parse(resp.content);
    items.value = obj.items || [];
  } catch {
    // ignore
  }
}

async function refreshAll() {
  refreshing.value = true;
  try {
    meta.value = await apiGetTask(taskId.value);
    files.value = await apiListFiles(taskId.value);

    if (meta.value.status === "extracted") {
      await loadResultItems();
    }
  } catch (e: any) {
    ElMessage.error(e.message || "刷新失败");
  } finally {
    refreshing.value = false;
  }
}

async function openFile(path: string) {
  try {
    const resp = await apiReadFile(taskId.value, path);
    fileTitle.value = path;
    fileContent.value = resp.content;
    fileViewerOpen.value = true;
  } catch (e: any) {
    ElMessage.error(e.message || "读取文件失败");
  }
}

async function startExtract(force = false) {
  extracting.value = true;
  try {
    await apiExtract(taskId.value, force);
    ElMessage.success("已触发抽取");
    await refreshAll();
  } catch (e: any) {
    ElMessage.error(e.message || "抽取失败");
    await refreshAll();
  } finally {
    extracting.value = false;
  }
}

async function openEvidence(itemIndex: number, field: string) {
  evidenceOpen.value = true;
  evidenceTitle.value = `证据｜item=${itemIndex}｜字段=${field}`;
  evidenceLoading.value = true;
  evidenceList.value = [];
  try {
    const resp = await apiEvidence(taskId.value, itemIndex, field);
    evidenceList.value = resp.evidence || [];
  } catch (e: any) {
    ElMessage.error(e.message || "获取证据失败");
  } finally {
    evidenceLoading.value = false;
  }
}

onMounted(async () => {
  await refreshAll();

  pollTimer = setInterval(async () => {
    try {
      const latest = await apiGetTask(taskId.value);
      const prevStatus = meta.value?.status;
      meta.value = latest;

      if (latest.status === "extracted") {
        await loadResultItems();
      }

      if (
        prevStatus &&
        prevStatus !== latest.status &&
        ["parsed", "extracted", "failed"].includes(String(latest.status))
      ) {
        await refreshAll();
      }
    } catch {
      // ignore
    }
  }, 1500);
});

onBeforeUnmount(() => {
  if (pollTimer) clearInterval(pollTimer);
});
</script>

<style scoped>
.task-page {
  width: 100%;
  padding: 16px;
  box-sizing: border-box;
  overflow-x: hidden;
}

.main-card {
  width: 100%;
  box-sizing: border-box;
}

.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}

.page-title {
  font-size: 18px;
  font-weight: 700;
  color: #303133;
}

.top-grid {
  display: grid;
  grid-template-columns: minmax(420px, 1fr) 560px;
  gap: 28px;
  margin-bottom: 24px;
  align-items: stretch;
}

.section-block {
  margin-bottom: 24px;
}

.section-block:last-child {
  margin-bottom: 0;
}

.section-title {
  font-size: 16px;
  font-weight: 700;
  color: #303133;
  margin-bottom: 14px;
}

.action-row {
  margin-top: 14px;
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
}

.progress-panel {
  min-height: 270px;
  border: 1px solid #e4e7ed;
  border-radius: 14px;
  background: linear-gradient(180deg, #fafcff 0%, #f6f9ff 100%);
  padding: 24px 24px 20px;
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  justify-content: center;
}

.progress-panel.idle {
  background: #fcfcfd;
}

.panel-title {
  font-size: 18px;
  font-weight: 700;
  color: #303133;
  margin-bottom: 18px;
}

.spinner-wrap {
  position: relative;
  width: 116px;
  height: 116px;
  margin: 0 auto 18px;
}

.spinner-ring {
  width: 116px;
  height: 116px;
  border-radius: 50%;
  border: 6px solid rgba(64, 158, 255, 0.18);
  border-top-color: #409eff;
  animation: spin 1s linear infinite;
  box-sizing: border-box;
}

.spinner-core {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 13px;
  color: #409eff;
  font-weight: 700;
}

.stage-line {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 12px;
  flex-wrap: wrap;
}

.stage-label {
  font-size: 15px;
  font-weight: 700;
  color: #303133;
}

.stage-desc {
  font-size: 13px;
  color: #909399;
}

.eta-row {
  margin-top: 14px;
  display: flex;
  gap: 14px;
  flex-wrap: wrap;
}

.eta-item {
  min-width: 160px;
  padding: 10px 12px;
  border-radius: 10px;
  background: #ffffff;
  border: 1px solid #ebeef5;
}

.eta-k {
  display: block;
  font-size: 12px;
  color: #909399;
  margin-bottom: 4px;
}

.eta-v {
  font-size: 15px;
  color: #303133;
  font-weight: 700;
}

.file-v {
  word-break: break-all;
  font-size: 13px;
}

.subtext {
  margin-top: 14px;
  font-size: 12px;
  line-height: 1.7;
  color: #909399;
}

.panel-empty {
  min-height: 220px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-direction: column;
  color: #909399;
  text-align: center;
}

.panel-empty-icon {
  font-size: 42px;
  margin-bottom: 12px;
}

.panel-empty-title {
  font-size: 16px;
  font-weight: 700;
  color: #606266;
  margin-bottom: 8px;
}

.panel-empty-desc {
  font-size: 13px;
  line-height: 1.8;
  max-width: 360px;
}

.file-browser-wrap {
  width: 100%;
}

.file-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin: 8px 0;
}

.file-path {
  flex: 1;
  min-width: 0;
  word-break: break-all;
  color: #606266;
}

.result-table-scroll {
  width: 100%;
  overflow-x: auto;
  overflow-y: hidden;
  box-sizing: border-box;
  padding-bottom: 4px;
}

.result-table {
  box-sizing: border-box;
}

.evidence-cell {
  display: flex;
  align-items: center;
  gap: 8px;
}

.empty-text {
  color: #909399;
}

.pkg-total-merged {
  width: 100%;
  height: 100%;
  min-height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: 600;
  color: #606266;
}

.result-table :deep(td.pkg-total-col) {
  vertical-align: middle !important;
}

.result-table :deep(td.pkg-total-col .cell) {
  height: 100%;
  min-height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 0;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

@media (max-width: 1280px) {
  .top-grid {
    grid-template-columns: 1fr;
  }

  .progress-panel {
    min-height: 250px;
  }
}
</style>
