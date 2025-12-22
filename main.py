import math
import logging
from dataclasses import dataclass, field

logging.basicConfig(level=logging.WARNING)

# 辅助函数：用于安全地获取值，如果是函数则执行它
def _get_effective_value(value, context):
    """
    如果 value 是可调用对象（函数），则传入 context 并执行它；
    否则，直接返回 value 本身。
    """
    if callable(value):
        try:
            return value(context)
        except Exception as e:
            logging.error(f"Error evaluating dynamic weight function: {e}")
            return 0  # 出错时返回一个默认值，避免程序崩溃
    return value


@dataclass
class ImpactFactor:
    mainval: any = 0.0
    subval: any = 0.0
    limit: float = math.inf
    othval: dict = field(default_factory=dict)

    def __post_init__(self):
        """在对象初始化后，验证一下初始值是否合法（如果是静态值的话）"""
        # 注意：这里我们无法验证动态函数，因为没有 context
        if not callable(self.mainval):
            self._clamp_value('mainval', self.mainval)
        if not callable(self.subval):
            self._clamp_value('subval', self.subval)
        # othval 的初始值检查可以在这里添加

    def _clamp_value(self, name, value):
        """将值限制在 limit 范围内"""
        if math.fabs(value) > math.fabs(self.limit):
            clamped_value = math.copysign(self.limit, value)
            logging.warning(f"Value for '{name}' ({value}) exceeds limit ({self.limit}). Clamped to {clamped_value}.")
            return clamped_value
        return value

    def set_othval(self, name, value):
        """设置其他权重，可以是数值或函数"""
        self.othval[name] = value

    def get_effective_values(self, context: dict = None) -> dict:
        """
        根据提供的上下文（context）计算并返回所有权重的最终有效值。

        :param context: 一个包含游戏世界状态的字典，例如 {'player_level': 5, 'time_of_day': 'night'}
        :return: 一个包含 'mainval', 'subval', 'othval' 有效数值的字典
        """
        context = context or {}

        effective_main = self._clamp_value('mainval', _get_effective_value(self.mainval, context))
        effective_sub = self._clamp_value('subval', _get_effective_value(self.subval, context))

        effective_oth = {}
        for key, value in self.othval.items():
            effective_oth[key] = self._clamp_value(key, _get_effective_value(value, context))

        return {
            'mainval': effective_main,
            'subval': effective_sub,
            'othval': effective_oth
        }

    def __add__(self, other):
        """
        两个 ImpactFactor 相加。
        如果权重是函数，则返回一个新的函数，该函数在调用时会计算两者的和。
        """
        if not isinstance(other, ImpactFactor):
            raise TypeError("Cannot add non-ImpactFactor object.")

        # 处理 mainval
        if callable(self.mainval) and callable(other.mainval):
            new_mainval = lambda ctx: self.mainval(ctx) + other.mainval(ctx)
        elif callable(self.mainval):
            new_mainval = lambda ctx: self.mainval(ctx) + other.mainval
        elif callable(other.mainval):
            new_mainval = lambda ctx: self.mainval + other.mainval(ctx)
        else:
            new_mainval = self.mainval + other.mainval

        # 处理 subval (与 mainval 类似)
        if callable(self.subval) and callable(other.subval):
            new_subval = lambda ctx: self.subval(ctx) + other.subval(ctx)
        elif callable(self.subval):
            new_subval = lambda ctx: self.subval(ctx) + other.subval
        elif callable(other.subval):
            new_subval = lambda ctx: self.subval + other.subval(ctx)
        else:
            new_subval = self.subval + other.subval

        # 处理 othval (与 mainval 类似)
        new_othval = self.othval.copy()
        for key, val in other.othval.items():
            self_val = new_othval.get(key, 0)
            if callable(self_val) and callable(val):
                new_othval[key] = lambda ctx, s=self_val, o=val: s(ctx) + o(ctx)
            elif callable(self_val):
                new_othval[key] = lambda ctx, s=self_val, o=val: s(ctx) + o
            elif callable(val):
                new_othval[key] = lambda ctx, s=self_val, o=val: s + o(ctx)
            else:
                new_othval[key] = self_val + val

        # 新的 limit 取两者中更严格的那个（绝对值更小的）
        new_limit = min(self.limit, other.limit, key=abs)

        return ImpactFactor(
            mainval=new_mainval,
            subval=new_subval,
            othval=new_othval,
            limit=new_limit
        )