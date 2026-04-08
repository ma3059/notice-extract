import { defineStore } from "pinia";
import type { TaskMeta, ItemSchema, TaskFilesResponse } from "../types";

export const useTaskStore = defineStore("task", {
  state: () => ({
    taskId: "" as string,
    meta: null as TaskMeta | null,
    items: [] as ItemSchema[],
    files: null as TaskFilesResponse | null
  }),
  actions: {
    setTaskId(id: string) {
      this.taskId = id;
    },
    setMeta(meta: TaskMeta) {
      this.meta = meta;
    },
    setItems(items: ItemSchema[]) {
      this.items = items;
    },
    setFiles(files: TaskFilesResponse) {
      this.files = files;
    },
    reset() {
      this.taskId = "";
      this.meta = null;
      this.items = [];
      this.files = null;
    }
  }
});