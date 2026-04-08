<template>
  <div class="upload-page">
    <el-card class="upload-card">
      <template #header>
        <div class="card-header">
          <div class="card-title">上传并解析</div>
          <el-button text @click="goDemoTask">已有 task_id？去任务页</el-button>
        </div>
      </template>

      <div class="upload-layout">
        <div class="upload-left">
          <el-form label-width="100px">
            <el-form-item label="公告文件">
              <el-upload
                :auto-upload="false"
                :limit="1"
                :show-file-list="false"
                :on-change="onNoticeChange"
                :on-remove="onNoticeRemove"
              >
                <el-button type="primary">选择公告文件（必选）</el-button>
                <template #tip>
                  <div class="form-tip">支持 docx/pdf（由后端解析）</div>
                </template>
              </el-upload>
              <div v-if="noticeFile" class="picked-text">已选：{{ noticeFile.name }}</div>
            </el-form-item>

            <el-form-item label="附件文件">
              <el-upload
                multiple
                :auto-upload="false"
                :show-file-list="false"
                :on-change="onAttachChange"
                :on-remove="onAttachRemove"
              >
                <el-button>选择附件（可多选）</el-button>
                <template #tip>
                  <div class="form-tip">扫描 PDF 由 MinerU OCR 生成 md</div>
                </template>
              </el-upload>
              <div v-if="attachments.length" class="picked-text">
                已选：{{ attachments.length }} 个附件
              </div>
            </el-form-item>

            <el-form-item>
              <el-button
                type="success"
                :loading="submitting"
                @click="startParse"
                :disabled="!noticeFile || submitting || parsingActive"
              >
                开始解析
              </el-button>
            </el-form-item>
          </el-form>
        </div>

        <div class="upload-right">
          <div class="progress-panel" :class="{ idle: !parsingActive }">
            <template v-if="parsingActive">
              <div class="panel-title">正在解析文件</div>

              <div class="spinner-wrap">
                <div class="spinner-ring"></div>
                <div class="spinner-core">解析中</div>
              </div>

              <div class="stage-line">
                <span class="stage-label">{{ parseStageText }}</span>
                <span class="stage-desc">{{ parseStepText }}</span>
              </div>

              <el-progress
                :percentage="parseProgress"
                :stroke-width="16"
                :show-text="true"
              />

              <div class="eta-row">
                <div class="eta-item">
                  <span class="eta-k">当前文件</span>
                  <span class="eta-v file-v">{{ parseCurrentFile }}</span>
                </div>
                <div class="eta-item">
                  <span class="eta-k">预计剩余</span>
                  <span class="eta-v">{{ formatSeconds(parseEtaSeconds) }}</span>
                </div>
              </div>

              <div class="subtext">
                {{ parseMessage }}
              </div>
            </template>

            <template v-else>
              <div class="panel-empty">
                <div class="panel-empty-icon">📄</div>
                <div class="panel-empty-title">解析进度展示区</div>
                <div class="panel-empty-desc">
                  点击“开始解析”后，这里会显示真实进度、阶段、当前文件和预计剩余时间。
                </div>
              </div>
            </template>
          </div>
        </div>
      </div>
    </el-card>

    <el-card class="desc-card">
      <template #header>
        <div class="card-title">说明</div>
      </template>
      <ul class="desc-list">
        <li>解析任务会先立即创建 task_id，再由后端后台执行。</li>
        <li>解析完成后会自动跳转任务页。</li>
      </ul>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { apiParse, apiGetTask } from "../api/task";
import { useRouter } from "vue-router";
import type { TaskMeta } from "../types";

const router = useRouter();

const noticeFile = ref<File | null>(null);
const attachments = ref<File[]>([]);
const submitting = ref(false);

const taskId = ref("");
const taskMeta = ref<TaskMeta | null>(null);
const parsingActive = ref(false);
let pollTimer: any = null;

function onNoticeChange(file: any) {
  noticeFile.value = file.raw as File;
}

function onNoticeRemove() {
  noticeFile.value = null;
}

function onAttachChange(_file: any, fileList: any[]) {
  attachments.value = fileList.map((x) => x.raw as File).filter(Boolean);
}

function onAttachRemove(_file: any, fileList: any[]) {
  attachments.value = fileList.map((x) => x.raw as File).filter(Boolean);
}

function stopPolling() {
  if (pollTimer) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
  parsingActive.value = false;
}

async function pollTask() {
  if (!taskId.value) return;

  const meta = await apiGetTask(taskId.value);
  taskMeta.value = meta;

  const status = meta.status;

  if (status === "parsed") {
    stopPolling();
    ElMessage.success("解析完成");
    router.push(`/task/${taskId.value}`);
    return;
  }

  if (status === "failed") {
    stopPolling();
    ElMessage.error(String(meta.detail?.error || "解析失败"));
  }
}

const parseProgress = computed(() => Number(taskMeta.value?.detail?.progress ?? 0));

const parseStageText = computed(() => {
  return String(taskMeta.value?.detail?.stage_text || "正在解析");
});

const parseStepText = computed(() => {
  const d = taskMeta.value?.detail;
  const cur = d?.current_step ?? 0;
  const total = d?.total_steps ?? 0;
  return total > 0 ? `第 ${cur}/${total} 步` : "";
});

const parseCurrentFile = computed(() => {
  return String(taskMeta.value?.detail?.current_file || "—");
});

const parseEtaSeconds = computed(() => {
  return Number(taskMeta.value?.detail?.eta_seconds ?? 0);
});

const parseMessage = computed(() => {
  return String(taskMeta.value?.detail?.message || "正在处理，请稍候...");
});

function formatSeconds(sec: number) {
  if (!sec || sec <= 0) return "—";
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  if (m <= 0) return `${s}秒`;
  return `${m}分${s}秒`;
}

async function startParse() {
  if (!noticeFile.value) return;

  submitting.value = true;
  try {
    const resp = await apiParse(noticeFile.value, attachments.value);
    taskId.value = resp.task_id;
    parsingActive.value = true;

    ElMessage.success(`任务已创建：${resp.task_id}`);

    await pollTask();

    if (pollTimer) clearInterval(pollTimer);
    pollTimer = setInterval(async () => {
      try {
        await pollTask();
      } catch {
        // ignore
      }
    }, 1500);
  } catch (e: any) {
    ElMessage.error(e.message || "解析失败");
  } finally {
    submitting.value = false;
  }
}

async function goDemoTask() {
  const { value } = await ElMessageBox.prompt("输入 task_id：", "跳转任务", {
    confirmButtonText: "确定",
    cancelButtonText: "取消",
    inputPlaceholder: "task_xxxxxxxxxxxx"
  }).catch(() => ({ value: "" } as any));

  if (value) router.push(`/task/${value}`);
}

onBeforeUnmount(() => {
  stopPolling();
});
</script>

<style scoped>
.upload-page {
  width: 100%;
}

.upload-card,
.desc-card {
  width: 100%;
  box-sizing: border-box;
}

.desc-card {
  margin-top: 16px;
}

.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}

.card-title {
  font-size: 16px;
  font-weight: 700;
  color: #303133;
}

.upload-layout {
  display: grid;
  grid-template-columns: minmax(420px, 1fr) 560px;
  gap: 28px;
  align-items: stretch;
}

.form-tip {
  opacity: 0.75;
  font-size: 12px;
}

.picked-text {
  margin-top: 6px;
  opacity: 0.85;
  color: #606266;
}

.progress-panel {
  min-height: 300px;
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
  min-height: 252px;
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

.desc-list {
  margin: 0;
  padding-left: 18px;
  opacity: 0.88;
  line-height: 1.9;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

@media (max-width: 1280px) {
  .upload-layout {
    grid-template-columns: 1fr;
  }

  .progress-panel {
    min-height: 260px;
  }
}
</style>