"""Metadata for governed indicators bound to cells in fixed ADS report layouts.

Only compare contracts selected and authorized by the caller. A compatible binding
does not establish that any physical row exists. Textual rules are never executed.
"""
import calendar
from datetime import date
import re
from typing import Annotated, Literal, Self

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, field_validator, model_validator

Frequency = Literal["DAY", "MONTH", "QUARTER", "YEAR"]
Code = Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")]
AssetId = Annotated[str, Field(min_length=1, max_length=32)]
Dimension = Annotated[str, Field(min_length=1, max_length=64)]
Dimensions = Annotated[list[Dimension], Field(max_length=32)]
Label = Annotated[str, Field(min_length=1, max_length=160)]
_FREQUENCIES = {"DAY": 1, "MONTH": 2, "QUARTER": 3, "YEAR": 4}
_NAMES = {"DAY": "日", "MONTH": "月", "QUARTER": "季", "YEAR": "年"}
_UNSPECIFIED = {"", "-", "—", "未知", "未登记", "未说明", "待确认", "待核定", "待核验", "?"}


def _day(value: object) -> date:
    if type(value) is date:
        return value
    if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return date.fromisoformat(value)
    raise ValueError("请填写 YYYY-MM-DD 格式的日期")


Day = Annotated[date, BeforeValidator(_day)]


class _Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, revalidate_instances="always")

    @field_validator("dimensions", "additiveDimensions", "dependencies", check_fields=False)
    @classmethod
    def distinct(cls, labels: list[str]) -> list[str]:
        if len(labels) != len({label.casefold() for label in labels}):
            raise ValueError("列表内容不可重复")
        return labels


class ResultSpec(_Contract):
    datasetId: AssetId
    columnId: Annotated[str, Field(min_length=1, max_length=40)]
    formCode: Code
    itemCode: Code
    position: str = Field(pattern=r"^[a-zA-Z]{1,4}[0-9]{1,7}$")
    formVersion: str = Field(min_length=1, max_length=64)
    frequency: Frequency
    dimensions: Dimensions
    additiveDimensions: Dimensions = Field(default_factory=list)
    conditions: str = Field(default="", max_length=2000)

    @field_validator("position")
    @classmethod
    def cell(cls, value: str) -> str:
        if value.rstrip("0").isalpha():
            raise ValueError("报表行号必须从 1 开始")
        return value.upper()

    @field_validator("conditions")
    @classmethod
    def description(cls, value: str) -> str:
        if value and (not re.search(r"[\u3400-\u9fff]", value) or re.search(
            r"(?i)(?:select\s+.+?\s+from|delete\s+from|update\s+\S+\s+set|insert\s+into|drop\s+table)\b",
            value, re.DOTALL,
        )):
            raise ValueError("请以中文说明结果定位规则，不要填写 SQL")
        return value

    @model_validator(mode="after")
    def additive_subset(self) -> Self:
        if not set(self.additiveDimensions).issubset(self.dimensions):
            raise ValueError("可汇总维度必须属于该结果的实际粒度")
        return self

    @property
    def coordinate(self) -> tuple[str, str, str, int]:
        # C06 and c6 denote the same cell. Preserve padding for display.
        column = self.position.rstrip("0123456789")
        return (self.formCode.casefold(), self.formVersion.casefold(),
                column, int(self.position[len(column):]))


class MetricSpec(_Contract):
    code: Code
    name: Label
    systemCode: str = Field(default="未分类", min_length=1, max_length=64)
    topic: str = Field(min_length=1, max_length=128)
    kind: Literal["BASE", "DERIVED", "COMPOSITE"]
    definition: str = Field(min_length=1, max_length=4000)
    unit: str = Field(min_length=1, max_length=64)
    geography: Label
    timeBehavior: Literal["SNAPSHOT", "FLOW", "RATIO", "AVERAGE"]
    formula: str = Field(default="", max_length=2000)
    dependencies: list[Code] = Field(default_factory=list, max_length=32)
    filters: str = Field(default="", max_length=2000)
    aggregation: str = Field(default="", max_length=512)
    nullPolicy: str = Field(default="", max_length=512)
    sourceTitle: str = Field(default="", max_length=300)
    sourceClause: str = Field(default="", max_length=4000)
    validFrom: Day
    results: list[ResultSpec] = Field(default_factory=list, max_length=64)

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if self.code.casefold() in {code.casefold() for code in self.dependencies}:
            raise ValueError("指标不可依赖自身")
        if self.kind == "BASE" and self.dependencies:
            raise ValueError("基础指标不可引用其他指标作为计算依赖")
        if self.kind == "DERIVED" and (not self.formula or not self.dependencies):
            raise ValueError("派生指标需要计算说明及至少一个依赖指标")
        if self.kind == "COMPOSITE" and (not self.formula or len(self.dependencies) < 2):
            raise ValueError("复合指标需要计算说明及至少两个依赖指标")
        if len(self.results) != len({result.coordinate for result in self.results}):
            raise ValueError("同一报表同一表样版本的行列位置重复")
        if self.timeBehavior in {"RATIO", "AVERAGE"} and any(r.additiveDimensions for r in self.results):
            raise ValueError("比率和均值不得配置直接相加的维度")
        return self


class ReuseNeed(_Contract):
    period: Day
    frequency: Frequency
    dimensions: Dimensions
    unit: str = Field(min_length=1, max_length=64)
    geography: Label


def _start(day: date, frequency: Frequency) -> date:
    month = {"QUARTER": (day.month - 1) // 3 * 3 + 1, "YEAR": 1}.get(frequency, day.month)
    return day if frequency == "DAY" else day.replace(month=month, day=1)


def _period_end(day: date, frequency: Frequency) -> bool:
    if frequency == "DAY":
        return True
    span = {"MONTH": 1, "QUARTER": 3, "YEAR": 12}[frequency]
    return day.month % span == 0 and day.day == calendar.monthrange(day.year, day.month)[1]


def assess(spec: MetricSpec, result: ResultSpec, need: ReuseNeed) -> dict:
    """No lookups or inference from display text. Reject before review before roll-up."""
    if result not in spec.results:
        return {"decision": "REJECT", "reasons": ["所选结果未绑定到该指标版本。"]}

    blocked, review = [], []
    if need.period < spec.validFrom:
        blocked.append("统计日早于指标口径的生效日。")
    if not _period_end(need.period, need.frequency):
        blocked.append(f"统计日不是所需的{_NAMES[need.frequency]}末。")
    elif not _period_end(need.period, result.frequency):
        blocked.append(f"固定报表只覆盖{_NAMES[result.frequency]}末，未覆盖该统计日。")
    if spec.unit != need.unit:
        blocked.append(f"单位不一致，结果为{spec.unit}，需求为{need.unit}。")
    if spec.geography != need.geography:
        blocked.append(f"地区归属不一致，结果按{spec.geography}，需求按{need.geography}。")

    missing = [d for d in need.dimensions if d not in result.dimensions]
    removed = [d for d in result.dimensions if d not in need.dimensions]
    if missing:
        blocked.append(f"缺少维度{'、'.join(missing)}，不能从汇总结果还原明细。")
    if removed:
        if spec.timeBehavior == "RATIO":
            blocked.append("比率不可直接相加或平均，需以同口径分子和分母重新计算。")
        elif spec.timeBehavior == "AVERAGE":
            blocked.append("均值不能直接相加或再次平均，需核对权重和统计范围后重算。")
        elif forbidden := [d for d in removed if d not in result.additiveDimensions]:
            blocked.append(f"未批准沿{'、'.join(forbidden)}汇总。")

    if _FREQUENCIES[result.frequency] > _FREQUENCIES[need.frequency]:
        blocked.append("固定报表频度较低，不能拆分到更细统计期。")
    elif result.frequency != need.frequency:
        if spec.timeBehavior == "SNAPSHOT":
            review.append("仅可核对同一截止日的期末快照，须确认结账批次，禁止跨期累加。")
        elif spec.timeBehavior == "FLOW":
            review.append("须核对期间连续、无重叠且非累计值后才能跨期汇总。")
        else:
            blocked.append("跨期比率或均值需从基础数据重算，不能直接合并报表值。")
    if spec.timeBehavior != "SNAPSHOT" and _start(need.period, need.frequency) < spec.validFrom:
        review.append("统计期内发生口径切换，请核对全期版本。")

    if blocked:
        return {"decision": "REJECT", "reasons": blocked}
    labels = {"单位": spec.unit, "地区归属": spec.geography, "过滤条件": spec.filters,
              "汇总规则": spec.aggregation, "缺失值处理": spec.nullPolicy, "制度名称": spec.sourceTitle,
              "条款": spec.sourceClause, "结果定位条件": result.conditions}
    absent = [label for label, value in labels.items() if value in _UNSPECIFIED]
    if absent:
        review.append(f"请补充或核实{'、'.join(absent)}。")
    if any(d in _UNSPECIFIED for d in result.dimensions):
        review.append("存在未明确的结果维度，请核对实际粒度。")
    if review:
        return {"decision": "REVIEW", "reasons": review}

    location = f"{result.formCode} 表样 {result.formVersion} 的 {result.position}（{result.itemCode}）"
    caveat = "判断仅依据登记的元数据，实际批次和数据是否齐备仍需核对。"
    if removed:
        return {"decision": "AGGREGATE", "reasons": [
            f"可在同一统计期内对{location}沿{'、'.join(removed)}汇总。请排除小计、合计和重复分组。",
            caveat,
        ]}
    return {"decision": "DIRECT", "reasons": [
        f"{location}的频度、维度、单位和地区归属与需求一致。", caveat,
    ]}
