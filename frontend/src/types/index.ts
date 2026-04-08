export type TaskStatus =
  | "created"
  | "parsing"
  | "parsed"
  | "parse_done"
  | "parse_failed"
  | "extracting"
  | "extracted"
  | "extract_done"
  | "extract_failed"
  | "failed";

export interface TaskProgressDetail {
  stage?: "parse" | "extract" | string;
  current_stage?: string;
  stage_text?: string;
  progress?: number;
  current_step?: number;
  total_steps?: number;
  elapsed_seconds?: number;
  eta_seconds?: number | null;
  current_file?: string | null;
  current_group?: string | null;
  file_count?: number;
  group_count?: number;
  message?: string | null;
  error?: string | null;
  parsed_dir?: string;
  result_dir?: string;
  outputs?: any[];
  items?: number;
  [key: string]: any;
}

export interface TaskMeta {
  task_id: string;
  status: TaskStatus;
  created_at: string;
  updated_at: string;
  detail?: TaskProgressDetail | null;
}

export interface EvidenceItem {
  field: string;
  source: string;
  start_line: number;
  end_line: number;
  snippet: string;
  block_id?: string;
}

export interface ItemSchema {
  类型: string | null;
  质量层次: string | null;

  品种名称: string | null;
  规格: string | null;
  型号: string | null;
  计量单位: string | null;

  生产厂家: string | null;
  中标企业: string | null;

  数量: number | null;
  单价: number | null;
  总金额: number | null;

  包总价: number | null;
  货币类型: string | null;
  质保期: string | null;

  价格备注: string | null;

  evidence?: EvidenceItem[];
  checks?: Record<string, any>;
}

export interface ParseResponse {
  task_id: string;
  status: string;
  files: string[];
  message?: string | null;
}

export interface ExtractResponse {
  task_id: string;
  status: string;
  items: ItemSchema[];
  message?: string | null;
}

export interface TaskFilesResponse {
  task_id: string;
  files: {
    parsed: string[];
    candidates: string[];
    result: string[];
    logs: string[];
  };
}

export interface ReadFileResponse {
  task_id: string;
  path: string;
  content: string;
}

export interface EvidenceResponse {
  task_id: string;
  item_index: number;
  field: string;
  evidence: EvidenceItem[];
}