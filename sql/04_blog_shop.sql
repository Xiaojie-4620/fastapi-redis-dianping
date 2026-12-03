-- =============================================================================
-- 达人探店：店铺 / 笔记 / 评论 建表脚本
--
-- 参照来源：hmdp.sql（黑马点评原始 dump，MySQL 5.6 时代的脚本）。
-- 本脚本按你的环境**重写成 MySQL 8**，并修掉了原表里几个会真正咬人的默认值。
--
-- 你的环境：MySQL 8.0.46，现有表（user / tb_voucher / tb_seckill_voucher /
-- tb_voucher_order）的排序规则都是 utf8mb4_0900_ai_ci，这里保持一致。
--
-- ---------------------------------------------------------------------------
-- 与 hmdp.sql 的差异（每一条都是故意的）
-- ---------------------------------------------------------------------------
-- 1. 去掉整数显示宽度：bigint(20) / int(8) / tinyint(1) -> bigint / int / tinyint。
--    MySQL 8.0.17 起显示宽度已废弃，照抄原表会收到一堆 deprecation 警告。
--
-- 2. tb_blog 的 comments 从 `NULL DEFAULT NULL` 改成 `NOT NULL DEFAULT 0`，
--    liked 也一起改成 NOT NULL DEFAULT 0。
--    原因：原表依赖默认值插入时 comments 是 NULL，之后
--    `UPDATE tb_blog SET comments = comments + 1` 的结果**永远是 NULL**
--    （NULL + 1 = NULL），评论数会一直涨不上去，而且不报错、极难查。
--
-- 3. tb_blog_comments 的 parent_id / answer_id 补上 `DEFAULT 0`。
--    原表是 NOT NULL 且无默认值，发一级评论时必须显式写 0，漏了就 INSERT 失败。
--
-- 4. tb_blog_comments.status 从 `NULL DEFAULT NULL` 改成 `NOT NULL DEFAULT 0`。
--    原表注释说「0 才是正常」却把默认值设成 NULL；只要你的查询用 status = 0 过滤，
--    没显式写 status 的评论就会因 NULL 被过滤掉 —— 刚发的评论自己都看不见。
--
-- 5. tb_blog.shop_id 改成 UNSIGNED（与 tb_shop.id 类型一致），
--    并给 shop_id / user_id / create_time 补上索引。
--    原表这几个字段上一个索引都没有，feed 按时间倒序、按作者查都会全表扫。
--
-- 6. 其余小修：tb_shop.x/y 去掉 UNSIGNED（DOUBLE UNSIGNED 在 MySQL 8 已废弃）、
--    tb_shop.sold/comments/score 补默认值 0、tb_follow 补 (user_id, follow_user_id) 唯一键
--    （原表没有，同一个关注关系能重复插入）。
--
-- ---------------------------------------------------------------------------
-- 两个刻意的选择
-- ---------------------------------------------------------------------------
-- * 全部用 CREATE TABLE IF NOT EXISTS，**脚本里没有任何 DROP**。
--   对比 hmdp.sql：它对 tb_voucher / tb_seckill_voucher / tb_voucher_order 都有
--   DROP TABLE IF EXISTS，整份执行会清掉你现有的券数据和订单。
--
-- * 不建外键，只建普通索引（和你 sql/03_voucher_order.sql 的做法一致）。
--   因为种子笔记的 user_id 要对上你自己的 user 表，有外键时插种子数据容易被卡住；
--   脏 shop_id 也会在写入时才暴露。想练「外键约束」可以之后自己加。
--
-- 执行顺序：先本脚本（04），再种子数据（05）。
-- =============================================================================

SET NAMES utf8mb4;

-- -----------------------------------------------------------------------------
-- tb_shop_type：店铺类型（发布笔记时用来给店铺分组）
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `tb_shop_type` (
  `id`          bigint UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
  `name`        varchar(32)     NULL DEFAULT NULL COMMENT '类型名称',
  `icon`        varchar(255)    NULL DEFAULT NULL COMMENT '图标',
  `sort`        int UNSIGNED    NULL DEFAULT NULL COMMENT '排序，小的在前',
  `create_time` timestamp       NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `update_time` timestamp       NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='店铺类型表';

-- -----------------------------------------------------------------------------
-- tb_shop：店铺（发布笔记时从这里选，笔记只存 shop_id）
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `tb_shop` (
  `id`          bigint UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
  `name`        varchar(128)    NOT NULL COMMENT '商铺名称',
  `type_id`     bigint UNSIGNED NOT NULL COMMENT '商铺类型的id，关联 tb_shop_type.id',
  `images`      varchar(1024)   NOT NULL COMMENT '商铺图片，多个以","隔开',
  `area`        varchar(128)    NULL DEFAULT NULL COMMENT '商圈，例如陆家嘴',
  `address`     varchar(255)    NOT NULL COMMENT '地址',
  `x`           double          NOT NULL COMMENT '经度。做「附近店铺」GEOADD 时用',
  `y`           double          NOT NULL COMMENT '纬度',
  `avg_price`   bigint UNSIGNED NULL DEFAULT NULL COMMENT '人均价格。注意单位是【元】，本项目其它金额字段多为【分】',
  `sold`        int UNSIGNED    NOT NULL DEFAULT 0 COMMENT '销量',
  `comments`    int UNSIGNED    NOT NULL DEFAULT 0 COMMENT '评论数量',
  `score`       int UNSIGNED    NOT NULL DEFAULT 0 COMMENT '评分，1~5 分，乘 10 保存（37 表示 3.7 分）',
  `open_hours`  varchar(32)     NULL DEFAULT NULL COMMENT '营业时间，例如 10:00-22:00',
  `create_time` timestamp       NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `update_time` timestamp       NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  KEY `idx_shop_type` (`type_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='店铺表';

-- -----------------------------------------------------------------------------
-- tb_blog：探店笔记
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `tb_blog` (
  `id`          bigint UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键。自增即可，不用 Redis 全局 ID 生成器（那个是给 tb_voucher_order.id 用的）',
  `shop_id`     bigint UNSIGNED NOT NULL COMMENT '关联 tb_shop.id',
  `user_id`     bigint UNSIGNED NOT NULL COMMENT '作者，关联 user.id。必须从 JWT 取，不要信任前端传的',
  `title`       varchar(255)    NOT NULL COMMENT '标题',
  `images`      varchar(2048)   NOT NULL COMMENT '探店照片，最多 9 张，多张以","隔开（接口层收发都是数组，入库前 join）',
  `content`     varchar(2048)   NOT NULL COMMENT '探店的文字描述',
  `liked`       int UNSIGNED    NOT NULL DEFAULT 0 COMMENT '点赞数量。真正的判重在 Redis 的 Set 里，这里只是冗余的总数',
  `comments`    int UNSIGNED    NOT NULL DEFAULT 0 COMMENT '评论数量',
  `create_time` timestamp       NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `update_time` timestamp       NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  KEY `idx_blog_shop` (`shop_id`),
  KEY `idx_blog_user` (`user_id`),
  KEY `idx_blog_create_time` (`create_time`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='探店笔记表';

-- -----------------------------------------------------------------------------
-- tb_blog_comments：笔记评论（只做两级：一级评论 + 它的回复）
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `tb_blog_comments` (
  `id`          bigint UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
  `user_id`     bigint UNSIGNED NOT NULL COMMENT '评论人，关联 user.id。从 JWT 取',
  `blog_id`     bigint UNSIGNED NOT NULL COMMENT '关联 tb_blog.id',
  `parent_id`   bigint UNSIGNED NOT NULL DEFAULT 0 COMMENT '所属一级评论的 id；一级评论填 0',
  `answer_id`   bigint UNSIGNED NOT NULL DEFAULT 0 COMMENT '被回复的那条评论 id；一级评论填 0',
  `content`     varchar(255)    NOT NULL COMMENT '回复的内容',
  `liked`       int UNSIGNED    NOT NULL DEFAULT 0 COMMENT '点赞数',
  `status`      tinyint         NOT NULL DEFAULT 0 COMMENT '状态：0 正常，1 被举报，2 禁止查看',
  `create_time` timestamp       NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `update_time` timestamp       NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  KEY `idx_comment_blog` (`blog_id`),
  KEY `idx_comment_parent` (`parent_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='探店笔记评论表';

-- -----------------------------------------------------------------------------
-- tb_follow：关注关系（这一版用不到，为后面「关注的人的笔记 feed」预留）
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `tb_follow` (
  `id`             bigint UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
  `user_id`        bigint UNSIGNED NOT NULL COMMENT '谁',
  `follow_user_id` bigint UNSIGNED NOT NULL COMMENT '关注了谁',
  `create_time`    timestamp       NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_user_follow` (`user_id`, `follow_user_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='关注表';
