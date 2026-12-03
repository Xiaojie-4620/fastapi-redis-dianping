/**
 * 达人探店 · 笔记 / 店铺 / 评论 类型定义
 *
 * 与后端契约一一对应，字段来源都标了对应的表，方便你写后端时对照：
 *
 *   tb_blog.id / shop_id / user_id / title / content / liked / comments / create_time
 *   tb_blog.images            库是「逗号拼接的 varchar(2048)」，**接口统一用数组**下发/接收
 *   join tb_shop.name         -> shopName
 *   join 你项目的 user 表      -> account / nickname / avatar（注意是 avatar，不是 icon）
 *
 * 命名约定与 types/voucher.ts 一致：后端 snake_case 出参转成 camelCase。
 *
 * 用户主页用到的 UserProfile / FollowUserItem 也放在这里 ——
 * 同属「达人探店」这一块的契约，散成两个文件反而要来回翻。
 * 等「我的关注」页做出来、关注相关的东西多到一屏放不下时，再抽 types/follow.ts。
 */
import type { PageResult } from './voucher'

// ---------------------------------------------------------------------------
// 与数据库对齐的硬限制（tb_blog 的列宽 + 注释里的「最多 9 张」）
// 放在契约层是为了让「表单校验」和「库限制」永远用同一个数字，不会对不上。
// ---------------------------------------------------------------------------
/** tb_blog.title varchar(255) */
export const NOTE_TITLE_MAX = 255
/** tb_blog.content varchar(2048) */
export const NOTE_CONTENT_MAX = 2048
/** tb_blog.images 注释：探店的照片，最多 9 张，多张以 "," 隔开 */
export const NOTE_IMAGE_MAX = 9
/** 允许上传的图片扩展名 —— 与后端 utils/upload.py::ALLOWED_EXT 保持一致
 *  （笔记配图和用户头像共用同一套规则，改一处要改三处：这里、utils/upload.py、
 *   以及后端那两个调用它的路由） */
export const NOTE_IMAGE_EXT = ['.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp']
/** 单张图片的大小上限（字节）—— 与后端 utils/upload.py::MAX_IMAGE_SIZE 保持一致 */
export const NOTE_IMAGE_MAX_BYTES = 5 * 1024 * 1024

// ---------------------------------------------------------------------------
// 店铺（发布笔记时选择）
// ---------------------------------------------------------------------------
/** tb_shop_type */
export interface ShopTypeItem {
  id: number
  name: string
  sort?: number | null
}

/** tb_shop，只取发布页用得上的列 */
export interface ShopItem {
  id: number
  name: string
  typeId: number
  area?: string | null
  address?: string | null
  /**
   * ⚠️ 均价，单位是**元**（tb_shop.avg_price 存的是 80、290 这种整数）。
   * 注意和本项目其它地方不一样 —— tb_voucher.pay_value 是「分」。
   */
  avgPrice?: number | null
  /** 评分，库里的值乘了 10（37 表示 3.7 分），展示时除以 10 */
  score?: number | null
  openHours?: string | null
}

/**
 * GET /api/shop/of/type 的 data 里的一项 —— 附近店铺。
 *
 * 在 ShopItem 基础上只多一个 distance。字段完全由后端 crud 组装：
 * 先用 Redis GEOSEARCH 按距离筛出 shop_id，再回 MySQL 补展示字段。
 *
 * ⚠️ 没有 x / y：前端要的是「离我几公里」，不是坐标 ——
 * 「我」在哪是本次请求传进去的 x/y（见 api/note.ts::fetchShopsByType），
 * 服务端算完距离后坐标就没用了，不必回传。
 */
export interface ShopWithDistance extends ShopItem {
  /**
   * 距当前位置的直线距离，单位**公里**。
   *
   * 后端来自 GEOSEARCH 的 WITHDIST（在 Redis 里算的就是 GEODIST 那套，
   * 球面距离，不是平面勾股）。可能是 0.95 这种小数，展示时按需换算成米。
   */
  distance: number
}

// ---------------------------------------------------------------------------
// 笔记
// ---------------------------------------------------------------------------
/** 笔记记录（列表项与详情通用） */
export interface NoteRecord {
  id: number
  shopId: number
  /** join tb_shop.name */
  shopName: string
  /** 作者，join 你项目的 user 表 */
  userId: number
  account: string
  nickname: string
  avatar?: string | null
  title: string
  content: string
  /** 后端把库里的逗号串 split 成数组下发；空图给 [] 而不是 [''] */
  images: string[]
  /** tb_blog.liked —— 点赞总数 */
  liked: number
  /** tb_blog.comments —— 评论总数 */
  comments: number
  createTime?: string | null
  /**
   * 当前登录用户是否已点赞。
   * 详情和列表接口都会下发（后端用 blog:liked:{blogId} 这个 Set 判断）。
   * 列表页是批量查的：一次 pipeline 把这一页所有笔记的 SISMEMBER 打包发出去，
   * 不是逐条查 —— 所以这里拿到的是真实状态，前端不用当 false 兜底。
   */
  isLiked?: boolean
  /**
   * 当前登录用户是否已关注作者。
   * 判断依据和点赞不同：不是 Redis，而是 tb_follow 里有没有 (我, 作者) 这一行
   * （后端 crud/blog.py::is_following）。同样只有详情接口会下发。
   */
  isFollowed?: boolean
}

/** GET /api/blog/list 的 data */
export type NoteListData = PageResult<NoteRecord>

/**
 * GET /api/blog/feed 的 data —— 关注流（Redis 收件箱）
 *
 * ⚠️ 它**不是** PageResult：收件箱是 Redis 的 ZSet，没有「总条数」这个概念
 * （`ZCOUNT` 数一次当然可以，但翻页根本不需要它）。翻页靠的是游标：
 * 上一页最后一条的 score。所以这里多带两个字段，用的时候要**原样传回**给后端。
 */
export interface FeedPage {
  records: NoteRecord[]
  /**
   * 下一页的游标：本页最后一条的 score（推送时间戳，单位秒）。
   * 到底了给 null —— 前端看到它就该把「加载更多」收起来。
   */
  minTime: number | null
  /**
   * 下一页要跳过几条「score 正好等于 minTime」的记录。
   *
   * 为什么需要它：同一秒内推送给同一个人的几篇笔记，score 完全一样。
   * 光用时间当游标，要么把上一页最后一条又捞一遍（闭区间），
   * 要么把同一秒的整批跳过（开区间）—— offset 就是用来消歧的。
   */
  offset: number
}

/** 发布笔记表单的草稿（UI 层） */
export interface NoteDraft {
  /** 选了哪家店，对应 tb_blog.shop_id */
  shopId: number
  /** 只用于本地回显/提示，不入库 */
  shopName: string
  title: string
  content: string
  images: string[]
}

/** POST /api/blog 的请求体 */
export interface PublishNotePayload {
  shopId: number
  title: string
  content: string
  images: string[]
}

/** POST /api/blog 的 data */
export interface PublishNoteResult {
  id: number
}

/**
 * POST /api/blog/upload 的 data
 *
 * 后端把文件存到 static/uploads/年/月/ 下，返回相对路径（形如
 * /static/uploads/2026/10/1a2b3c.jpg）。这个地址可以直接放进 <img src>，
 * 也可以原样塞进发布笔记的 images 数组 —— 所以 BlogCreate 的契约没变。
 */
export interface UploadedImage {
  url: string
}

/** PUT /api/blog/like/{id} 的 data（点赞/取消点赞是同一个接口切换） */
export interface LikeResult {
  /** 操作之后的状态：true 已点赞，false 已取消 */
  isLiked: boolean
  /** 操作之后的点赞总数 */
  liked: number
}

/**
 * PUT /api/follow/{userId} 的 data（关注/取关是同一个接口切换）
 *
 * 只回状态、不回粉丝数：这一版主页也不展示粉丝数，
 * 等真要做「我的关注」页时再决定要不要在响应里带上它。
 */
export interface FollowResult {
  /** 操作之后的状态：true 已关注，false 已取关 */
  isFollowed: boolean
}

// ---------------------------------------------------------------------------
// 用户主页（点笔记详情的头像进来）
// ---------------------------------------------------------------------------
/**
 * GET /api/user/{userId} 的 data —— 某个用户的公开主页资料。
 *
 * ⚠️ 它和 api/auth.ts 的 AuthUser（GET /api/user/me）**不是**同一个东西，别互相赋值：
 * 1. **没有 email**。看别人的主页不该拿到对方邮箱，后端 schema 里就没有这个字段，
 *    顺手把 AuthUser 拿来当这个用是编译不过的（那边 email 是必填）；
 * 2. **多两个关注状态** —— isFollowed（我关注了 TA）和 isFollowedBy（TA 关注了我），
 *    都不是 user 表的列，是后端顺手查 tb_follow 填进来的。
 *    「互相关注」不单独下发，由这两个推出来，见下面 isFollowedBy 的注释。
 */
export interface UserProfile {
  id: number
  account: string
  nickname: string
  avatar?: string | null
  gender?: number | null
  /** 个性签名；没填时后端给 null，页面上兜底成「这个人很懒，什么都没有留下」 */
  signature?: string | null
  isFollowed: boolean
  /**
   * TA 是否关注了我（「TA 是我的粉丝」）。
   *
   * ⚠️ 「互相关注」**不单独下发、也不单独存**，而是由 `isFollowed && isFollowedBy`
   * 推出来（见 UserProfileView.vue::isMutual）。为什么不后端直接给一个算好的 isMutual：
   * 本地点「取消关注」时只会更新 isFollowed，那个算好的 isMutual 是页面加载时的死值，
   * 会出现「已经取关了按钮还写着互相关注」。给两个原始事实、前端推导，
   * 取关的瞬间它自己就塌成 false，全程不用再发一次请求。
   */
  isFollowedBy?: boolean
}

/**
 * GET /api/follow/mutual/{userId} 的 data 里的一项 —— 共同关注的人。
 *
 * 形状和 LikeUserItem 一模一样（userId / nickname / avatar），
 * 所以后端的组装逻辑可以直接抄 crud/blog.py::list_blog_likes 那一套。
 */
export interface FollowUserItem {
  userId: number
  nickname: string
  avatar?: string | null
}

/**
 * GET /api/blog/{id}/likes 的 data 里的一项 —— 点赞的人
 *
 * 用于详情页底部「谁觉得很赞」那一行头像。
 *
 * ⚠️ 这个数组**不等于**点赞总数（看 NoteRecord.liked），它有两点不同：
 * 1. 后端只取**最早点赞的 10 个**（ZSet 的 ZRANGE 0 9），所以长度最多 10；
 * 2. 总数里有种子数据（tb_blog.liked 建表时就有），而这些人根本不在 Redis 里，
 *    所以 liked=12 而这里只回来 2 个人是完全正常的。
 *    文案要写成「等 12 人觉得很赞」，不能把两者当成一个数。
 */
export interface LikeUserItem {
  userId: number
  nickname: string
  avatar?: string | null
}

// ---------------------------------------------------------------------------
// 评论
// ---------------------------------------------------------------------------
/**
 * 评论项。只做两级：
 *   - 一级评论：parentId = 0，replies 里放它的回复
 *   - 回复：parentId = 所属一级评论 id
 *
 * ⚠️ 后端的坑（来自 tb_blog_comments 的建表语句）：
 *   parent_id / answer_id 是 NOT NULL 且**没有默认值**，发一级评论必须显式写 0；
 *   status 默认是 NULL 但「0 才是正常」，如果你的查询用 status = 0 过滤，
 *   插入时不显式写 0 就会是 NULL —— 刚发的评论自己都查不出来。
 */
export interface CommentItem {
  id: number
  userId: number
  nickname: string
  avatar?: string | null
  content: string
  liked: number
  createTime?: string | null
  /** 一级评论为 0；回复为所属一级评论的 id */
  parentId: number
  /** 回复的目标评论 id；一级评论为 0 */
  answerId: number
  /** 回复的是谁（answerId 那条评论的作者昵称），一级评论为 null */
  answerNickname?: string | null
  /** 仅一级评论有：它的回复列表 */
  replies?: CommentItem[]
}

/** POST /api/blog/{id}/comment 的请求体 */
export interface PublishCommentPayload {
  content: string
  /** 发一级评论传 0 或省略；回复传所属一级评论 id */
  parentId?: number
  /** 发一级评论传 0 或省略；回复传被回复的那条评论 id */
  answerId?: number
}

/** POST /api/blog/{id}/comment 的 data */
export interface PublishCommentResult {
  id: number
}
