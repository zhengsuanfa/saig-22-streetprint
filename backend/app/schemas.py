"""Request/response contracts (camelCase JSON). These drive the OpenAPI document at /api/v1/openapi.json."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

Provider = Literal["procedural", "saig", "volc", "test-stub"]
Simulate = Optional[Literal["upstream_timeout_once", "upstream_timeout_always"]]


class ErrorInfo(BaseModel):
    code: str
    message: str
    details: Optional[Any] = None
    requestId: str


class ErrorBody(BaseModel):
    error: ErrorInfo


class SessionIn(BaseModel):
    label: str = Field(default="设计师", max_length=40)


class SessionOut(BaseModel):
    token: str
    ownerId: str
    role: str
    label: str


class MeOut(BaseModel):
    ownerId: str
    role: str
    roleLabel: str
    label: str
    isDemo: bool


class FileOut(BaseModel):
    id: str
    name: str
    mime: str
    size: int
    sha256: str
    url: str
    downloadUrl: str


class ProjectIn(BaseModel):
    theme: str = Field(..., max_length=60, description="江岸主题，如 巴公房子")
    location: str = Field(default="", max_length=80)
    motifs: List[str] = Field(default_factory=list, max_length=8)
    stylePrefs: List[str] = Field(default_factory=list, max_length=6)
    requirements: str = Field(default="", max_length=100)
    preserveArchitecture: bool = True
    architectureConstraints: str = Field(default="", max_length=200)

    @field_validator("theme")
    @classmethod
    def theme_not_blank(cls, v: str) -> str:
        v = (v or "").strip()
        if not v:
            raise ValueError("主题不能为空")
        if len(v) < 2:
            raise ValueError("主题至少 2 个字")
        return v

    @field_validator("motifs")
    @classmethod
    def motifs_clean(cls, v: List[str]) -> List[str]:
        out = []
        for m in v:
            m = (m or "").strip()
            if not m:
                continue
            if len(m) > 12:
                raise ValueError("单个元素不超过 12 个字")
            if m not in out:
                out.append(m)
        return out


class ProjectPatch(BaseModel):
    theme: Optional[str] = Field(default=None, max_length=60)
    location: Optional[str] = Field(default=None, max_length=80)
    motifs: Optional[List[str]] = Field(default=None, max_length=8)
    stylePrefs: Optional[List[str]] = Field(default=None, max_length=6)
    requirements: Optional[str] = Field(default=None, max_length=100)
    preserveArchitecture: Optional[bool] = None
    architectureConstraints: Optional[str] = Field(default=None, max_length=200)
    version: int = Field(..., description="乐观锁：当前版本号，不一致返回 409")

    @field_validator("theme")
    @classmethod
    def theme_not_blank(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        v = v.strip()
        if len(v) < 2:
            raise ValueError("主题不能为空且至少 2 个字")
        return v


class SpecOut(BaseModel):
    id: str
    product: str
    label: str
    widthMm: float
    heightMm: float
    bleedMm: float
    safeInsetMm: float
    dpi: int
    origin: str
    version: int
    bleedSizeMm: List[float]
    rasterPx: List[int]
    safeSizeMm: List[float]
    updatedAt: datetime


class SpecIn(BaseModel):
    label: Optional[str] = Field(default=None, max_length=40)
    widthMm: float
    heightMm: float
    bleedMm: float
    safeInsetMm: float = 5
    dpi: int = 300
    version: Optional[int] = None


class SpecImportItem(BaseModel):
    id: str
    label: Optional[str] = None
    widthMm: float
    heightMm: float
    bleedMm: float
    safeInsetMm: float = 5
    dpi: int = 300


class ProjectOut(BaseModel):
    id: str
    theme: str
    location: str
    motifs: List[str]
    stylePrefs: List[str]
    requirements: str
    preserveArchitecture: bool
    architectureConstraints: str
    isSample: bool
    activeRevisionId: Optional[str]
    version: int
    createdAt: datetime
    updatedAt: datetime
    specs: List[SpecOut] = []


class ReviewOut(BaseModel):
    id: str
    status: str
    statusLabel: str
    reviewer: str
    basis: str
    notes: str
    reviewedAt: Optional[datetime]


class ReviewIn(BaseModel):
    status: Literal["approved", "rejected", "not_applicable"]
    reviewer: str = Field(..., min_length=2, max_length=60)
    basis: str = Field(..., min_length=4, max_length=500, description="对照的可靠依据：自拍照片编号、文保公示、档案出处等")
    notes: str = Field(default="", max_length=500)


class VersionOut(BaseModel):
    id: str
    designId: str
    number: int
    status: str
    provider: str
    modelVersion: str
    seed: Optional[int]
    requestId: str
    promptSummary: str
    generatedAt: Optional[datetime]
    master: Optional[FileOut]
    thumb: Optional[FileOut]
    masterW: int
    masterH: int
    keyRegions: List[Dict[str, Any]]
    palette: List[str]
    aiGenerated: bool
    isSample: bool
    depictsArchitecture: bool
    error: Optional[Dict[str, Any]]
    jobId: Optional[str]
    review: Optional[ReviewOut]
    sourceCodes: List[str]
    createdAt: datetime
    aiMeta: Optional[Dict[str, Any]] = None


class DesignOut(BaseModel):
    id: str
    revisionId: str
    slot: str
    styleKey: str
    name: str
    locked: bool
    activeVersionId: Optional[str]
    activeVersion: Optional[VersionOut]
    versionCount: int


class DesignPatch(BaseModel):
    locked: Optional[bool] = None
    activeVersionId: Optional[str] = None


class JobOut(BaseModel):
    id: str
    kind: str
    status: str
    progress: float
    attempts: int
    maxAttempts: int
    error: Optional[Dict[str, Any]]
    result: Optional[Dict[str, Any]]
    log: List[Dict[str, Any]]
    projectId: Optional[str]
    createdAt: datetime
    startedAt: Optional[datetime]
    finishedAt: Optional[datetime]
    nextRunAt: Optional[datetime]
    cancelRequested: bool


class RevisionOut(BaseModel):
    id: str
    projectId: str
    number: int
    params: Dict[str, Any]
    provider: str
    status: str
    isSample: bool
    jobId: Optional[str]
    createdAt: datetime
    isActive: bool
    designs: List[DesignOut]


PROMPT_MAX = 600
Slot = Literal["A", "B", "C"]


class GenerationIn(BaseModel):
    provider: Optional[Provider] = Field(default=None, description="留空 = 自动：SAIG 可用且本会话允许调用收费 AI 时用 saig；否则用本地程序生成（非 AI），并在版本里写明原因")
    referenceSourceIds: List[str] = Field(default_factory=list, max_length=6)
    simulate: Simulate = Field(default=None, description="演练：模拟上游超时（仅评委演示/测试环境）")
    prompts: Dict[Slot, str] = Field(default_factory=dict, description="自定义提示词正文（仅 AI 生成，按套 A/B/C）：替换主题/风格/元素/要求部分；原貌与无文字约束由服务端固定附加")

    @field_validator("prompts")
    @classmethod
    def _prompts(cls, v: Dict[str, str]) -> Dict[str, str]:
        out = {}
        for k, s in v.items():
            s = (s or "").strip()
            if len(s) < 4:
                raise ValueError(f"方案 {k} 的提示词至少 4 个字")
            if len(s) > PROMPT_MAX:
                raise ValueError(f"方案 {k} 的提示词最多 {PROMPT_MAX} 字")
            out[k] = s
        return out


class PromptPreviewIn(BaseModel):
    theme: str = Field(min_length=1, max_length=60)
    location: str = Field(default="", max_length=60)
    stylePrefs: List[str] = Field(default_factory=list, max_length=6)
    motifs: List[str] = Field(default_factory=list, max_length=8)
    requirements: str = Field(default="", max_length=100)
    preserveArchitecture: bool = True
    architectureConstraints: str = Field(default="", max_length=200)


class GenerationOut(BaseModel):
    revision: RevisionOut
    job: JobOut


class RegenerateIn(BaseModel):
    provider: Optional[Provider] = Field(default=None, description="留空 = 自动：SAIG 可用且本会话允许调用收费 AI 时用 saig；否则用本地程序生成（非 AI），并在版本里写明原因")
    simulate: Simulate = None


class RegenerateOut(BaseModel):
    version: VersionOut
    job: JobOut


class GeometryOut(BaseModel):
    x0: float
    y0: float
    w: float
    h: float
    covers_bleed: bool
    covers_trim: bool
    effective_ppi: float
    uncovered_mm2: float


class PlacementOut(BaseModel):
    id: str
    projectId: str
    designId: str
    designVersionId: str
    slot: str
    designName: str
    product: str
    scaleX: float
    scaleY: float
    offsetXMm: float
    offsetYMm: float
    lockRatio: bool
    viewMode: str
    version: int
    canUndo: bool
    geometry: Optional[GeometryOut]
    spec: SpecOut
    masterW: int
    masterH: int
    master: Optional[FileOut]
    thumb: Optional[FileOut]
    keyRegions: List[Dict[str, Any]]
    updatedAt: datetime


class PlacementPatch(BaseModel):
    scaleX: Optional[float] = None
    scaleY: Optional[float] = None
    offsetXMm: Optional[float] = None
    offsetYMm: Optional[float] = None
    lockRatio: Optional[bool] = None
    viewMode: Optional[Literal["scene", "flat"]] = None
    center: Optional[bool] = Field(default=None, description="true: 位移归零（居中）")
    version: int


class SourceOut(BaseModel):
    id: str
    code: str
    kind: str
    kindLabel: str
    title: str
    authorOrTool: str
    license: str
    evidence: str
    evidencePath: str
    sha256: str
    acquiredAt: Optional[datetime]
    usageScope: str
    purpose: str
    aiLabel: str
    aiLabelPosition: str
    designVersionId: Optional[str]
    linkedVersionIds: List[str]
    file: Optional[FileOut]
    missing: List[str]
    complete: bool
    isSample: bool
    version: int
    createdAt: datetime


class SourcePatch(BaseModel):
    title: Optional[str] = Field(default=None, max_length=120)
    authorOrTool: Optional[str] = Field(default=None, max_length=120)
    license: Optional[str] = Field(default=None, max_length=200)
    evidence: Optional[str] = Field(default=None, max_length=2000)
    evidencePath: Optional[str] = Field(default=None, max_length=300)
    usageScope: Optional[str] = Field(default=None, max_length=120)
    aiLabel: Optional[str] = Field(default=None, max_length=60)
    aiLabelPosition: Optional[str] = Field(default=None, max_length=120)
    acquiredAt: Optional[datetime] = None
    version: int


class CheckOut(BaseModel):
    id: str
    label: str
    status: str
    blocking: bool
    detail: str
    value: Optional[Any] = None


class PreflightItem(BaseModel):
    placementId: str
    preflightId: Optional[str]
    designId: str
    designVersionId: str
    slot: str
    designName: str
    product: str
    productLabel: str
    status: str
    checks: List[CheckOut]
    spec: Dict[str, Any]
    transform: Dict[str, Any]


class PreflightOut(BaseModel):
    projectId: str
    status: str
    readyCount: int
    total: int
    items: List[PreflightItem]
    checkedAt: datetime


class ExportIn(BaseModel):
    mode: Literal["production", "proof"] = "production"
    includeProof: bool = True


class ExportOut(BaseModel):
    id: str
    projectId: str
    mode: str
    status: str
    jobId: Optional[str]
    file: Optional[FileOut]
    items: List[Dict[str, Any]]
    manifest: Dict[str, Any]
    blocked: List[Dict[str, Any]]
    createdAt: datetime
    finishedAt: Optional[datetime]


class ExportStartOut(BaseModel):
    export: ExportOut
    job: Optional[JobOut]


class DemoOut(BaseModel):
    token: str
    demoId: str
    projectId: str
    label: str


class ResetIn(BaseModel):
    confirm: str = Field(..., description="必须为 RESET，防误触")


class JudgeRunIn(BaseModel):
    caseId: str = Field(..., max_length=40)
    input: Optional[Dict[str, Any]] = None


class ManualVerdictIn(BaseModel):
    verdict: Literal["pass", "fail", "blocked", "untested"]
    reviewer: str = Field(..., min_length=2, max_length=60)
    note: str = Field(default="", max_length=1000)
