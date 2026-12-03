-- =============================================================================
-- 优惠券 / 秒杀券 建表脚本
-- 对应资料图片：资料/tb_voucher.jpg、资料/tb_seckill_voucher.jpg
-- 数据库：与项目其余表保持一致（config/db.py 中为 news_app）
-- =============================================================================

-- -----------------------------------------------------------------------------
-- tb_voucher：优惠券主表（普通券与秒杀券共用）
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `tb_voucher` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT COMMENT '主键',
  `shop_id` bigint(20) unsigned DEFAULT NULL COMMENT '商铺id',
  `title` varchar(255) NOT NULL COMMENT '代金券标题',
  `sub_title` varchar(255) DEFAULT NULL COMMENT '副标题',
  `rules` varchar(1024) DEFAULT NULL COMMENT '使用规则',
  `pay_value` bigint(10) unsigned NOT NULL COMMENT '支付金额，单位是分。例如200代表2元',
  `actual_value` bigint(10) NOT NULL COMMENT '抵扣金额，单位是分。例如200代表2元',
  `type` tinyint(1) unsigned NOT NULL DEFAULT '0' COMMENT '0，普通券；1，秒杀券',
  `status` tinyint(1) unsigned NOT NULL DEFAULT '1' COMMENT '1，上架；2，下架；3，过期',
  `create_time` timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `update_time` timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=7 DEFAULT CHARSET=utf8mb4 COMMENT='优惠券表';

-- -----------------------------------------------------------------------------
-- tb_seckill_voucher：秒杀券扩展表，主键即 tb_voucher.id（一对一）
--
-- 【与图片的唯一差异】图片里 begin_time / end_time 的默认值是
--   DEFAULT '0000-00-00 00:00:00'
-- 该零值日期在 MySQL 5.7+ 的严格模式（NO_ZERO_DATE）下无法建表，因此这里
-- 改成 DEFAULT CURRENT_TIMESTAMP（字段仍为 NOT NULL，插入时请显式赋值）。
-- 如果你的 MySQL 是非严格模式，想完全照抄图片，把这两行换成：
--   `begin_time` timestamp NOT NULL DEFAULT '0000-00-00 00:00:00' COMMENT '生效时间',
--   `end_time`   timestamp NOT NULL DEFAULT '0000-00-00 00:00:00' COMMENT '失效时间',
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `tb_seckill_voucher` (
  `voucher_id` bigint(20) unsigned NOT NULL COMMENT '关联的优惠券的id',
  `stock` int(8) unsigned NOT NULL COMMENT '库存',
  `create_time` timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `begin_time` timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '生效时间',
  `end_time` timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '失效时间',
  `update_time` timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`voucher_id`) USING BTREE,
  KEY `idx_begin_end` (`begin_time`, `end_time`),
  CONSTRAINT `fk_seckill_voucher_voucher` FOREIGN KEY (`voucher_id`) REFERENCES `tb_voucher` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='秒杀优惠券表，与优惠券是一对一关系';
