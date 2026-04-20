# 公告要素抽取系统 — Open API 对接文档

**版本：** v1.0  
**更新日期：** 2026-04-08

---

## 概述

### 服务地址

请向系统管理员确认实际部署地址，格式如下：

```
http://<服务器IP>:<端口>
```

### 协议规范

| 项目 | 说明 |
|------|------|
| 传输协议 | HTTP |
| 数据格式 | JSON（上传文件接口使用 multipart/form-data） |
| 字符编码 | UTF-8 |
| 接口前缀 | `/api/open` |

### 调用顺序

```
① 创建任务  →  ② 上传公告  →  ③ 上传附件（可选）  →  ④ 启动处理  →  ⑤ 轮询结果
```

步骤 ③ 可省略（无附件时跳过），步骤 ④ 调用后立即返回，处理在后台异步执行，需通过步骤 ⑤ 轮询直到完成。

---

## 任务状态说明

| status | 含义 |
|--------|------|
| `created` | 已创建，等待上传 |
| `parsing` | 附件解析中 |
| `parsed` | 附件解析完成 |
| `extracting` | AI 要素抽取中 |
| `extracted` | 处理完成，可取结果 |
| `failed` | 处理失败 |

---

## 接口列表

### 1. 创建任务

| 项目 | 值 |
|------|----|
| 方法 | `POST` |
| 路径 | `/api/open/tasks` |
| 请求体 | 无 |

**响应：**

```json
{
  "task_id": "task_3a9f1c8b20e4",
  "status": "created"
}
```

---

### 2. 上传公告

| 项目 | 值 |
|------|----|
| 方法 | `POST` |
| 路径 | `/api/open/tasks/{task_id}/notice` |
| Content-Type | `application/json` |

**请求体：**

```json
{
  "html": "<html>公告正文 HTML 内容...</html>"
}
```

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `html` | string | 是 | 公告完整 HTML 文本 |

**响应：**

```json
{
  "task_id": "task_3a9f1c8b20e4",
  "status": "notice_saved",
  "chars": 12480
}
```

---

### 3. 上传附件

| 项目 | 值 |
|------|----|
| 方法 | `POST` |
| 路径 | `/api/open/tasks/{task_id}/attachments` |
| Content-Type | `application/json` |

**请求体：**

```json
{
  "url": "https://example.com/files/货物清单.pdf"
}
```

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `url` | string | 是 | 附件文件的 HTTP/HTTPS 下载链接，服务端自动下载 |

支持的附件格式：`.pdf` / `.docx` / `.png` / `.jpg` / `.jpeg`

每次调用传一个链接，多个附件需多次调用。

**响应：**

```json
{
  "task_id": "task_3a9f1c8b20e4",
  "filename": "货物清单.pdf",
  "status": "attachment_saved"
}
```

---

### 4. 启动处理

| 项目 | 值 |
|------|----|
| 方法 | `POST` |
| 路径 | `/api/open/tasks/{task_id}/run` |
| Content-Type | `application/json` |

**请求体：**

```json
{}
```

| 字段 | 类型 | 必填 | 默认值 | 说明 |
|------|------|------|--------|------|
| `force` | boolean | 否 | `false` | 传 `true` 可强制重新处理已完成的任务 |

**响应：**

```json
{
  "task_id": "task_3a9f1c8b20e4",
  "status": "processing",
  "message": "任务已接受，正在后台处理"
}
```

---

### 5. 获取结果

| 项目 | 值 |
|------|----|
| 方法 | `GET` |
| 路径 | `/api/open/tasks/{task_id}/result` |

**响应 — 处理中：**

```json
{
  "task_id": "task_3a9f1c8b20e4",
  "status": "extracting",
  "progress": 65,
  "message": "正在调用大模型抽取结构化数据"
}
```

**响应 — 处理完成：**

```json
{
  "task_id": "task_3a9f1c8b20e4",
  "status": "extracted",
  "items": [
    {
      "类型": "直采",
      "质量层次": "进口",
      "品种名称": "高速离心机",
      "规格": "转速 ≥ 15000rpm",
      "型号": "CF-16RX",
      "计量单位": "台",
      "生产厂家": "日立工机株式会社",
      "中标企业": "北京某某仪器有限公司",
      "数量": 2,
      "单价": 85000.00,
      "总金额": 170000.00,
      "包总价": null,
      "货币类型": "人民币",
      "质保期": "3年",
      "价格备注": null
    }
  ]
}
```

**响应 — 处理失败：**

```json
{
  "task_id": "task_3a9f1c8b20e4",
  "status": "failed",
  "error": "失败原因描述"
}
```

**响应字段说明（仅 `extracted` 时）：**

| 字段 | 类型 | 说明 |
|------|------|------|
| `类型` | string\|null | `直采` 或 `维保` |
| `质量层次` | string\|null | `国产` 或 `进口` |
| `品种名称` | string\|null | 采购物资名称 |
| `规格` | string\|null | 产品规格 |
| `型号` | string\|null | 产品型号 |
| `计量单位` | string\|null | 数量单位 |
| `生产厂家` | string\|null | 生产厂商 |
| `中标企业` | string\|null | 中标供应商 |
| `数量` | number\|null | 采购数量 |
| `单价` | number\|null | 单价（元） |
| `总金额` | number\|null | 总金额（元） |
| `包总价` | number\|null | 采购包合计总价 |
| `货币类型` | string\|null | 货币单位 |
| `质保期` | string\|null | 质保期限 |
| `价格备注` | string\|null | 区间价等非单值价格时的原文备注 |

所有字段均可能为 `null`，请做空值处理。

---

## 错误码

| HTTP 状态码 | 原因 |
|-------------|------|
| `400` | 请求参数有误（html 为空、附件格式不支持、未上传内容即启动等） |
| `404` | task_id 不存在 |
| `409` | 状态冲突（任务处理中或已完成但未传 force） |
| `500` | 服务器内部错误 |

错误响应格式：

```json
{
  "detail": "错误描述信息"
}
```
