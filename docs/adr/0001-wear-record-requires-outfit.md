# 0001 — WearRecord 必须先搭成 Outfit 再标记

用户每天标记"今天穿了什么"时,必须先把所穿物品组织为一个 `Outfit`(可以是单件 Outfit)再写入 `WearRecord`,不能直接对 `ClothingItem` 标记穿着。

考虑过的替代方案是让 `WearRecord` 直接关联 `ClothingItem`,用户可以独立标记"我今天穿了 X 单品",推荐算法分两路处理。拒绝的原因:会产生"穿单品算不算穿着"的歧义,推荐效果会因双数据源而劣化,且要求"先组成 Outfit"反过来给推荐算法提供完整信号(色彩协调、季节、场合都隐含在 Outfit 标签里)。
