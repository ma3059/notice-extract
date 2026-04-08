import { createRouter, createWebHistory } from "vue-router";
import UploadView from "../views/UploadView.vue";
import TaskView from "../views/TaskView.vue";

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: "/", component: UploadView },
    { path: "/task/:taskId", component: TaskView, props: true }
  ]
});

export default router;
