import { http } from "./http";
import type {
  ParseResponse,
  TaskMeta,
  ExtractResponse,
  TaskFilesResponse,
  ReadFileResponse,
  EvidenceResponse
} from "../types";

export async function apiParse(notice: File | null, attachments: File[]): Promise<ParseResponse> {
  const form = new FormData();
  if (notice) form.append("notice", notice);
  for (const f of attachments) form.append("attachments", f);

  const { data } = await http.post<ParseResponse>("/api/parse", form, {
    headers: { "Content-Type": "multipart/form-data" }
  });
  return data;
}

export async function apiGetTask(taskId: string): Promise<TaskMeta> {
  const { data } = await http.get<TaskMeta>(`/api/task/${taskId}`);
  return data;
}

export async function apiExtract(taskId: string, force: boolean = false): Promise<ExtractResponse> {
  const { data } = await http.post<ExtractResponse>(`/api/extract/${taskId}`, null, {
    params: { force: Boolean(force) }
  });
  return data;
}

export async function apiListFiles(taskId: string): Promise<TaskFilesResponse> {
  const { data } = await http.get<TaskFilesResponse>(`/api/task/${taskId}/files`);
  return data;
}

export async function apiReadFile(taskId: string, path: string): Promise<ReadFileResponse> {
  const { data } = await http.get<ReadFileResponse>(`/api/task/${taskId}/file`, {
    params: { path }
  });
  return data;
}

export async function apiEvidence(taskId: string, itemIndex: number, field: string): Promise<EvidenceResponse> {
  const f = (field ?? "").trim();
  const { data } = await http.get<EvidenceResponse>(`/api/task/${taskId}/evidence`, {
    params: { item_index: itemIndex, field: f }
  });
  return data;
}