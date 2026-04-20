# 目录结构

```bash
notice-extract/
├── README.md
├── .env.example
├── .gitignore
│
├── docker/                          # 部署与镜像
│   ├── compose.yml                  # 统一入口（支持 profiles 分阶段启动）
│   ├── mineru.Dockerfile            # MinerU OCR 解析镜像
│   ├── vllm.Dockerfile              # vLLM 推理镜像（可选：也可直接用官方镜像）
│   ├── api.Dockerfile               # 后端 API 服务镜像
│   └── scripts/
│       ├── run_parse.sh             # 仅启动解析阶段（mineru）并退出
│       ├── run_extract.sh           # 仅启动抽取阶段（vllm + api）
│       └── run_all.sh               # 串行：parse -> extract（单卡模式）
│
├── backend/                         # 后端（FastAPI/Flask 都行，推荐 FastAPI）
│   ├── app/
│   │   ├── main.py                  # 入口：路由注册、生命周期、全局异常处理
│   │   ├── api/                     # 路由层（只做入参出参）
│   │   │   ├── routes_parse.py      # /api/parse：创建任务、触发解析
│   │   │   ├── routes_extract.py    # /api/extract：抽取字段、返回结果
│   │   │   ├── routes_task.py       # /api/task/{id}：查询任务状态/结果
│   │   │   └── routes_files.py      # /api/task/{id}/download：下载md/json
│   │   │
│   │   ├── core/                    # 核心配置/工具
│   │   │   ├── config.py            # 读取 env/yaml，统一配置对象
│   │   │   ├── logging.py           # 结构化日志配置
│   │   │   ├── paths.py             # 统一路径约定（task dir/data dir）
│   │   │   └── errors.py            # 业务错误码/异常类
│   │   │
│   │   ├── schemas/                 # Pydantic 模型（强约束输出）
│   │   │   ├── task.py              # TaskStatus, TaskMeta
│   │   │   ├── parse.py             # ParseRequest/Response
│   │   │   ├── extract.py           # ExtractRequest/Response
│   │   │   └── items.py             # 字段表格 ItemSchema（品种名称/规格/…）
│   │   │
│   │   ├── services/                # 业务服务层（核心逻辑在这里）
│   │   │   ├── task_service.py      # 任务创建/状态机/落盘/幂等
│   │   │   ├── storage_service.py   # 文件存储：raw/parsed/result 的读写
│   │   │   ├── mineru_service.py    # 触发 MinerU（容器内/子进程/命令行）
│   │   │   ├── preprocess_service.py # md 清洗、候选片段筛选 extract_candidates.md
│   │   │   ├── llm_service.py       # 调 vLLM OpenAI API 兼容接口
│   │   │   ├── postcheck_service.py # 规则校验：数量*单价≈总额、必填字段等
│   │   │   └── evidence_service.py  # 字段证据定位（页码/段落/表格行）
│   │   │
│   │   ├── pipelines/               # 串行流水线封装（方便单卡分阶段）
│   │   │   ├── parse_pipeline.py    # raw -> parsed(md/json_blocks)
│   │   │   └── extract_pipeline.py  # parsed -> items.json + checks + evidence
│   │   │
│   │   └── utils/
│   │       ├── hash.py              # 文件hash（增量/去重/缓存）
│   │       ├── textnorm.py          # 数字/金额/单位规范化
│   │       └── tableops.py          # 表格转行列、合并单元格处理（如果需要）
│   │
│   ├── tests/                       # 单测（最该测：表格抽取 & 校验）
│   └── requirements.txt
│
├── prompts/                         # LLM 提示词模板（版本化管理）
│   ├── extract_items.system.md      # 系统提示（禁止编造/缺失置null）
│   ├── extract_items.user.md        # 用户提示（输入片段/输出schema）
│   └── examples/
│       ├── example_input.md
│       └── example_output.json
│
├── configs/                         # 配置文件（建议 yaml）
│   ├── app.yaml                     # 应用配置：task_dir、最大并发、清理策略
│   ├── mineru.yaml                  # MinerU 参数：输出格式、OCR开关、语言等
│   ├── extract.yaml                 # 抽取配置：字段列表、阈值、候选筛选规则
│   └── models.yaml                  # vLLM 模型名、max_tokens、temperature等
│
├── data/                            # 运行时数据（不要进git）
│   ├── tasks/                       # 任务工作区（核心）
│   │   └── <task_id>/               # 每个请求一个目录，幂等可重跑
│   │       ├── meta.json            # 任务元信息：文件hash、创建时间、状态
│   │       ├── raw/                 # 前端原始上传文件（公告/附件）
│   │       │   ├── notice.docx
│   │       │   └── attachments/
│   │       │       ├── a1.pdf
│   │       │       └── a2.pdf
│   │       ├── parsed/              # MinerU/解析结果（可重用缓存）
│   │       │   ├── notice.md
│   │       │   ├── a1.md
│   │       │   ├── a2.md
│   │       │   ├── blocks.json      # 结构化块：标题/段落/表格/页码
│   │       │   └── images/          # OCR中间图（可选）
│   │       ├── candidates/          # 供 LLM 用的“候选片段”
│   │       │   ├── extract_candidates.md
│   │       │   └── evidence_map.json
│   │       ├── result/              # 最终产物（返回前端）
│   │       │   ├── items.json       # 字段表格（结构化）
│   │       │   ├── checks.json      # 校验结果
│   │       │   └── response.json    # 汇总响应（前端直接用）
│   │       └── logs/                # 每任务日志（便于排错）
│   │           ├── parse.log
│   │           └── extract.log
│   │
│   ├── cache/                       # 缓存（同一附件hash复用解析结果）
│   │   ├── mineru/                  # OCR 缓存：hash -> parsed输出
│   │   └── llm/                     # 抽取缓存：input_hash -> output
│   │
│   └── tmp/                         # 临时文件（可定期清理）
│
├── frontend/                        # 可选：前端（如果你要一体化）
│   ├── src/
│   └── package.json
│
└── scripts/                         # 本地开发脚本
    ├── dev_parse.py                 # 本地跑解析（不走API）
    ├── dev_extract.py               # 本地跑抽取（不走API）
    ├── clean_tasks.py               # 清理过期任务
    └── smoke_test.py                # 冒烟测试：上传->parse->extract
```

# 前端目录

```bash
frontend/
├── index.html
├── package.json
├── vite.config.ts
└── src/
    ├── main.ts
    ├── App.vue
    ├── api/
    │   ├── http.ts
    │   └── task.ts
    ├── router/
    │   └── index.ts
    ├── types/
    │   └── index.ts
    ├── views/
    │   ├── UploadView.vue
    │   ├── TaskView.vue
    │   └── ResultView.vue
    └── components/
        ├── TaskStatus.vue
        ├── FileViewer.vue
        └── EvidenceViewer.vue

cd D:\google\notice-extract\frontend
python -m  http.server 5173 --bind 0.0.0.0

netsh interface portproxy add v4tov4 listenport=4173 listenaddress=0.0.0.0 connectport=4173 connectaddress=172.22.101.6

netsh advfirewall firewall add rule name="Vite Preview 4173" dir=in action=allow protocol=TCP localport=4173
```

