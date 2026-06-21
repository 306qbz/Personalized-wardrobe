# 0003 — `RecommendContext.season` 必须是显式字段,不能从 `target_date` 推断

`RecommendContext` 包含 `season: Season` 作为显式字段,由调用方传入,不从 `target_date.month` 自动推断。理由是季节(夏装/冬装所属)和天气(今天冷不冷)是两个正交维度——成都六月可能严寒,哈尔滨七月也常穿薄外套;由天气服务 / 用户位置 / 季节切换显式给出季节更准确。

考虑过的替代方案是从 `target_date.month` 推断季节。原型阶段实际跑过这条路径:DATE -3°C 在 6 月推断为 SUMMER,SUMMER 衣物里没有厚度 3 的(厚毛衣/羊毛大衣都属于秋冬),推荐结果直接为空——典型的"代码看起来对,数据走不通"。拒绝这条路径,改用显式字段。
