# Personalized Wardrobe

一个让用户录入自己衣物、从已有衣橱中推荐穿搭、保存与复用搭配的 App。每个 User 拥有独立的衣橱和搭配集。

## 身份

**User**:
拥有独立衣橱和搭配集的个人。
_Avoid_: Member、Account(Account 指的是登录凭证,不是用户本人)

## 衣物

**ClothingItem**:
用户衣橱中的一件具体实物,带图片,拥有分类、颜色、季节等属性。新录入的 ClothingItem 在用户确认前,其自动识别出的元数据是"待确认"的。
_Avoid_: Garment(过于正式)、Item(太泛)、Product(暗示是商品)

**ClothingCategory**:
ClothingItem 所属的顶级分类,共 6 个:上装、下装、外套、鞋、包、配饰。
_Avoid_: Type(过于宽泛)、Kind(模糊)

**Color**:
ClothingItem 的颜色,包含一个必填的 `primary`(主色)和一个可选的 `secondary`(辅色)。颜色词 = 基础色名(白 / 黑 / 灰 / 米 / 棕 / 红 / 橙 / 黄 / 绿 / 蓝 / 紫 / 粉)+ 修饰词(深、浅、亮、暗),如"深蓝"、"米白"。
_Avoid_: ColorName(冗余)、Hue(暗示 HSL 技术细节)

**Tag**:
用户为 ClothingItem 或 Outfit 附加的自由文本标签,用于表达风格、场景、品牌等无法穷举的维度。
_Avoid_: Label(易和 UI 标签混淆)、Keyword(SEO 味道)

**Season**:
衣物适配的季节,枚举值:春 / 夏 / 秋 / 冬。一件 ClothingItem 可同时属于多个 Season(例:薄外套同时属于春和秋)。
_Avoid_: Weather(天气是某一天的状态,不是衣物属性)

## 搭配

**Outfit**:
用户保存的一套穿搭,由若干 ClothingItem 组成,带场合和季节标签,可命名、可复用。默认仅 Owner 可见;Owner 可选将其"分享到灵感广场"使其他用户可见。
_Avoid_: Look(过于时尚行业)、Set(过于宽泛)、Combination(机械感)

**Occasion**:
Outfit 适用的场合。系统预设 5 个固定值:上班、休闲、正式、运动、约会;用户可自建自定义值。
_Avoid_: Event(暗示是单次事件)、Scene(易和 UI 场景混淆)

**WearRecord**:
一次穿着事件,记录某个 User 在某一天穿了某个 Outfit。User 必须先把当天所穿物品组织为一个 Outfit(可以是单件)再标记,不能直接对 ClothingItem 标记穿着。用于避免推荐重复、回看历史、生成"距上次穿 N 天前"等提示。
_Avoid_: History(过于宽泛)、Log(暗示是系统日志而非用户行为)
