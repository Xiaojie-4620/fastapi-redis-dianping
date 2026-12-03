-- =============================================================================
-- 秒杀券测试数据：分别造一张「抢购中」「未开始」「已售罄」的券，方便前端看效果
-- 用法：先把下面的 @now 换成一个固定时间，或者直接用 NOW() 相关表达式。
-- =============================================================================

-- 券 1：正在抢购中（库存 100）
INSERT INTO `tb_voucher`
  (`id`, `shop_id`, `title`, `sub_title`, `rules`, `pay_value`, `actual_value`, `type`, `status`)
VALUES
  (1, 1, '100元代金券', '周一至周五可用', '全场通用\n不可叠加\n不与其他优惠同享', 8000, 10000, 1, 1);

INSERT INTO `tb_seckill_voucher` (`voucher_id`, `stock`, `begin_time`, `end_time`)
VALUES (1, 100, DATE_SUB(NOW(), INTERVAL 1 HOUR), DATE_ADD(NOW(), INTERVAL 3 HOUR));

-- 券 2：还没开始（1 小时后开抢，库存 50）
INSERT INTO `tb_voucher`
  (`id`, `shop_id`, `title`, `sub_title`, `rules`, `pay_value`, `actual_value`, `type`, `status`)
VALUES
  (2, 1, '50元代金券（限时秒杀）', '今晚 20:00 开抢', '每人不限张数\n仅限堂食', 2000, 5000, 1, 1);

INSERT INTO `tb_seckill_voucher` (`voucher_id`, `stock`, `begin_time`, `end_time`)
VALUES (2, 50, DATE_ADD(NOW(), INTERVAL 1 HOUR), DATE_ADD(NOW(), INTERVAL 2 HOUR));

-- 券 3：已售罄（库存 0，仍在活动时间内）
INSERT INTO `tb_voucher`
  (`id`, `shop_id`, `title`, `sub_title`, `rules`, `pay_value`, `actual_value`, `type`, `status`)
VALUES
  (3, 2, '9.9元咖啡券', '手慢无', '每人限购 1 张', 990, 3000, 1, 1);

INSERT INTO `tb_seckill_voucher` (`voucher_id`, `stock`, `begin_time`, `end_time`)
VALUES (3, 0, DATE_SUB(NOW(), INTERVAL 1 HOUR), DATE_ADD(NOW(), INTERVAL 1 HOUR));

-- 券 4：普通券（用于前端「普通券」Tab）
INSERT INTO `tb_voucher`
  (`id`, `shop_id`, `title`, `sub_title`, `rules`, `pay_value`, `actual_value`, `type`, `status`)
VALUES
  (4, 1, '200元代金券', '随时可买，无需抢购', '不可叠加使用', 16000, 20000, 0, 1);

-- 券 5：普通券（已过期，用于看置灰效果）
INSERT INTO `tb_voucher`
  (`id`, `shop_id`, `title`, `sub_title`, `rules`, `pay_value`, `actual_value`, `type`, `status`)
VALUES
  (5, 2, '30元代金券（已过期）', '活动已结束', '仅限新用户', 1500, 3000, 0, 3);

-- 说明：Redis 侧不需要预热也能跑通基本流程；
-- 学习「库存预热 + Lua 原子扣减」时，再把 stock 写入 Redis：
--   SET seckill:stock:1 100
