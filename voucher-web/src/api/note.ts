/**
 * 达人探店 · 笔记 / 店铺 / 评论 接口（前端已按这份契约接好，后端需要你实现）
 *
 * ⚠️ 这些接口后端**还没有**。建议新建
 *      router/blog.py  models/blog.py  schemas/blog.py  crud/blog.py
 *    然后在 main.py 里 app.include_router(blog_router)。
 *
 * 契约一览（统一响应体 { msg, data, detail }，msg 承载 200/400/401/404/500）：
 *
 *   GET  /api/shop/types                 店铺类型列表（发布页分组用）
 *   GET  /api/shop/list?typeId=          店铺列表（发布页选择用，typeId 可省略=全部）
 *
 *   POST /api/blog                       发布笔记   body: { shopId, title, content, images[] }
 *   POST /api/blog/upload                上传一张配图（multipart/form-data，字段名 file）-> { url }
 *   GET  /api/blog/list?current=&size=   笔记列表（分页，按 create_time 倒序）
 *   GET  /api/blog/feed?lastTime=&offset= 关注流（Redis 收件箱，**滚动分页**）
 *   GET  /api/blog/user/{userId}         某个用户发过的笔记（用户主页的「笔记」Tab）
 *   GET  /api/blog/{id}                  笔记详情
 *   PUT  /api/blog/like/{id}             点赞 / 取消点赞（toggle，返回最新状态）
 *   PUT  /api/follow/{userId}            关注 / 取关作者（toggle，返回最新状态）
 *   GET  /api/blog/likes/{id}            点赞的人（最多 10 个，最早点赞的在前）
 *   GET  /api/blog/{id}/comments         评论列表（两级）
 *   POST /api/blog/{id}/comment          发评论 / 回复
 *
 * 用户主页（点笔记详情的头像进来）：
 *   GET  /api/user/{userId}              某个用户的公开主页资料（含 isFollowed）
 *   GET  /api/follow/mutual/{userId}     共同关注 —— ⚠️ 后端还没写，见下方 fetchMutualFollows
 *
 * 登录相关：
 *   request.ts 会自动带上 Authorization: Bearer <token>。
 *   需要身份的接口（发布笔记 / 点赞 / 发评论）**必须从 token 取 userId**，
 *   不要信任 body 里传的 userId，否则谁都能冒名发笔记。
 *
 * 与 tb_blog 的对应关系：
 *   images 接口传数组 -> 入库前 ','.join(images)；查出来 images.split(',') 再下发
 *   liked / comments / create_time 由库或后端维护，前端不传
 */
import { request } from './request'
import type {
  CommentItem,
  FeedPage,
  FollowResult,
  FollowUserItem,
  LikeResult,
  LikeUserItem,
  NoteDraft,
  NoteListData,
  NoteRecord,
  PublishCommentPayload,
  PublishCommentResult,
  PublishNotePayload,
  PublishNoteResult,
  ShopItem,
  ShopTypeItem,
  ShopWithDistance,
  UploadedImage,
  UserProfile
} from '@/types/note'

// ------------------------------- 店铺 -------------------------------

/** 店铺类型列表（美食 / KTV / 丽人·美发 …），对应 tb_shop_type */
export function fetchShopTypes() {
  return request<ShopTypeItem[]>('/api/shop/types')
}

/**
 * 店铺列表，对应 tb_shop。
 * @param typeId 可选，按店铺类型过滤；不传表示全部
 */
export function fetchShopList(typeId?: number) {
  return request<ShopItem[]>('/api/shop/list', {
    query: { typeId }
  })
}

/**
 * 附近店铺 —— GET /api/shop/of/type?typeId=&x=&y=&current=
 *
 * 后端先用 Redis 的 GEOSEARCH 在这个类型的 GEO 集合（`shop:geo:{typeId}`，
 * 由 utils/warmup.py 把 tb_shop 的 x/y GEOADD 进去）里，以 (x, y) 为圆心、
 * 默认 5 公里为半径筛出 shop_id 并按距离升序，再回 MySQL 补展示字段。
 * 所以返回的数组**已经按距离从近到远排好**，前端不要再自己排（也排不准，
 * 因为拿到的只有服务端算好的 distance）。
 *
 * ⚠️ x / y 的对应关系别搞反：x = **经度**（longitude），y = **纬度**（latitude）。
 * navigator.geolocation 回给你的 coords 里，longitude 往 x 上放、latitude 往 y 上放 ——
 * 这俩反了会有几公里的偏差，而且不报错，最难查。
 *
 * 关于半径：`radius` 是搜索半径（公里），直接喂给后端的 GEOSEARCH。
 * 不传时按 5 走（和后端 Query 的默认值一致）。后端上限卡在 50。
 *
 * @param radius  搜索半径，单位公里
 * @param current 预留的分页参数，后端目前忽略（结果只按 count=20 截断），传 1 即可
 */
export function fetchShopsByType(typeId: number, x: number, y: number, radius = 5, current = 1) {
  return request<ShopWithDistance[]>('/api/shop/of/type', {
    query: { typeId, x, y, radius, current }
  })
}

// ------------------------------- 笔记 -------------------------------

/**
 * 发布笔记。
 * 成功后后端返回新笔记的 id（tb_blog.id 是自增，不需要全局 ID 生成器）。
 */
export function publishNote(draft: NoteDraft) {
  const payload: PublishNotePayload = {
    shopId: draft.shopId,
    title: draft.title,
    content: draft.content,
    images: draft.images
  }
  return request<PublishNoteResult>('/api/blog/publish', {
    method: 'POST',
    body: payload
  })
}

/**
 * 上传一张探店笔记的配图。
 *
 * 后端：POST /api/blog/upload，接收 multipart/form-data，字段名为 file。
 * 返回 { url } —— 形如 /static/uploads/2026/10/xxxxxxxx.jpg，可以直接放进 <img src>，
 * 发布笔记时把它原样塞进 images 数组即可，所以 BlogCreate 的契约完全没变。
 *
 * 关于 FormData：api/request.ts 会识别出它是 FormData，于是不设 Content-Type
 * （留给浏览器自己加 boundary）、也不做 JSON 序列化。这里只要把文件塞进去就行。
 */
export function uploadNoteImage(file: File) {
  const form = new FormData()
  // 字段名必须和后端 upload_image(file: UploadFile = File(...)) 的参数名一致
  form.append('file', file)
  return request<UploadedImage>('/api/blog/upload', { method: 'POST', body: form })
}

/** 笔记列表（分页）。返回 PageResult<NoteRecord>，records 里每项要带上作者昵称/头像和店铺名 */
export function fetchNoteList(current = 1, size = 10) {
  return request<NoteListData>('/api/blog/list', {
    query: { current, size }
  })
}

/**
 * 关注流 —— GET /api/blog/feed?lastTime=&offset=&size=
 *
 * 我关注的人发过的笔记，数据来自 Redis 收件箱 ZSet（`blog:inbox:{我}`，
 * member = 笔记 id，score = 推送时间）。
 *
 * ⚠️ 这是**滚动分页**，和 fetchNoteList 的页码分页不是一回事，别把两者互相套用：
 *   lastTime  传上一页返回的 minTime；
 *   offset    传上一页返回的 offset；
 *   首页两个都不传（lastTime 省略 = 从最新开始）。传 undefined 时 request.ts 会
 *   直接把这个参数从 URL 里去掉，所以后端只要把「lastTime 缺省」当成 +inf 处理即可。
 *
 * ⚠️ 下面这几个 `size = 10` 是**装饰性的默认值**：目前所有调用处都显式传了
 * 组件里的 SIZE 常量，所以改这里的数字不会有任何效果。
 * 真正要调页大小请改 `components/FeedView.vue`（关注流）或 `components/NoteFeed.vue`（发现）。
 *
 * 最容易错的一环在后端：`ZREVRANGEBYSCORE` 的 max 必须用**闭区间**配合 offset，
 * 改用开区间 `(minTime` 会把「同一秒推送的那批笔记」整批跳过。
 */
export function fetchFollowFeed(lastTime?: number | null, offset = 0, size = 10) {
  return request<FeedPage>('/api/blog/feed', {
    query: { lastTime: lastTime ?? undefined, offset, size }
  })
}

/** 笔记详情（会带上 isLiked，供点赞按钮显示当前用户的状态） */
export function fetchNoteDetail(id: number) {
  return request<NoteRecord>(`/api/blog/${id}`)
}

/**
 * 点赞 / 取消点赞。同一个接口做切换，返回操作后的最新状态与总数，
 * 这样前端不用自己猜 +1 还是 -1（并发下猜错就会显示错数字）。
 */
export function toggleNoteLike(id: number) {
  return request<LikeResult>(`/api/blog/like/${id}`, { method: 'PUT' })
}

/**
 * 关注 / 取关作者。同样是 toggle 一个接口，返回操作后的最新状态。
 *
 * 注意这里传的是**作者的用户 id**（笔记详情的 userId），不是笔记 id ——
 * 关注关的是人，不是这条笔记。所以详情页必须把 userId 下发下来。
 *
 * 之所以先放在 note.ts 而不是新开 api/follow.ts：目前只有笔记详情页用它。
 * 等做「用户主页 / 我的关注」时如果多出好几个接口，再抽一个文件更合适。
 */
export function toggleFollow(userId: number) {
  return request<FollowResult>(`/api/follow/${userId}`, { method: 'PUT' })
}

/**
 * 点赞的人 —— 详情页底部「谁觉得很赞」那一行头像。
 *
 * 后端从 Redis 的 ZSet（blog:liked:{id}）里 ZRANGE 取最早点赞的 10 个 user_id，
 * 再用一次 `WHERE id IN (...)` 把昵称和头像批量查回来。
 *
 * ⚠️ 路径是 `/api/blog/likes/{id}`（likes 在前），不是 `/{id}/likes` ——
 * 和后端 router/blog.py 里注册的一致。注意它和 `/{id}/comments` 的形状不同，
 * 以后要统一的话两边一起改。
 *
 * 注意它**不是**点赞总数：最多 10 个，而且种子里那些赞的人在 Redis 里根本不存在。
 * 「等 N 人」里的 N 要用笔记详情里的 liked，不能用这个数组的长度。
 */
export function fetchNoteLikers(blogId: number) {
  return request<LikeUserItem[]>(`/api/blog/likes/${blogId}`)
}

/** 评论列表：返回一级评论数组，每条一级评论的 replies 里带它的回复 */
export function fetchNoteComments(id: number) {
  return request<CommentItem[]>(`/api/blog/${id}/comments`)
}

/**
 * 发评论 / 回复。
 * 只返回新评论 id，前端随后重新拉一次评论列表 ——
 * 这样比让后端拼一份完整的 CommentItem（含作者昵称/头像）省事，也不会两边不一致。
 * 一级评论：parentId / answerId 都传 0（或省略）。
 */
export function publishComment(blogId: number, payload: PublishCommentPayload) {
  return request<PublishCommentResult>(`/api/blog/${blogId}/comment`, {
    method: 'POST',
    body: {
      parentId: 0,
      answerId: 0,
      ...payload
    }
  })
}

// --------------------------- 用户主页（看别人的主页）---------------------------

/**
 * 某个用户的公开主页资料 —— GET /api/user/{userId}
 *
 * ⚠️ 注意路径挂在 /api/user 下面，不在 /api/blog —— 因为查的是「人」不是「笔记」，
 * 以后「我的关注」之类的页也要用同一个接口。
 * （写注释时别给这两个路径加粗：路径以斜杠开头，加粗的收尾星号会和那个斜杠
 *   连成块注释的结束符，整段注释提前断掉 —— 这个文件里就踩过一次。）
 *
 * 后端那边这个路由必须声明在 `GET /me` 的**后面**：FastAPI 按注册顺序匹配，
 * "/me" 和 "/{user_id}" 形状一样（都是一段），反过来的话 /api/user/me 会先撞上
 * /{user_id}，而 user_id 是 int，解析 "me" 直接 422 —— 表现是「个人中心打不开了」，
 * 但错在新增的这个接口上，很容易查错方向。
 */
export function fetchUserProfile(userId: number) {
  return request<UserProfile>(`/api/user/${userId}`)
}

/**
 * 某个用户发过的笔记 —— GET /api/blog/user/{userId}
 *
 * 和 fetchNoteList 同构（都是 PageResult<NoteRecord>），区别只有：
 * 只返回这个人的笔记，且按发布时间倒序（主 feed 是按点赞数排的）。
 * 后端**不会**因为「这人不存在」返回 404，只返回空列表 —— 所以这里不用当错误处理。
 */
export function fetchUserNotes(userId: number, current = 1, size = 10) {
  return request<NoteListData>(`/api/blog/user/${userId}`, {
    query: { current, size }
  })
}

/**
 * 共同关注 —— GET /api/follow/mutual/{userId}
 *
 * 语义：**当前登录用户和 TA 都关注了的人**。注意「我」不在参数里，
 * 后端从 token 解（和点赞/发笔记一个规矩，别让前端传自己的 id）。
 *
 * ⚠️ 这个接口后端**还没写**（由你来实现）。前端已经按这个路径接好了：
 * 拉失败时「共同关注」Tab 会显示一句提示 + 后端该补什么，不会让整页崩掉。
 * 如果你最后起的名字不是这个，改这一行就行 —— 只有这里引用它。
 *
 * 后端思路（tb_follow 自连接，不需要 Redis）：
 *   tb_follow f1 JOIN tb_follow f2 ON f1.follow_user_id = f2.follow_user_id
 *   JOIN user u ON u.id = f1.follow_user_id
 *   WHERE f1.user_id = :me AND f2.user_id = :target
 * 返回的 userId/nickname/avatar 和 LikesUserResult 同构，可以照抄
 * crud/blog.py::list_blog_likes 的组装方式。
 */
export function fetchMutualFollows(userId: number) {
  return request<FollowUserItem[]>(`/api/follow/mutual/${userId}`)
}
