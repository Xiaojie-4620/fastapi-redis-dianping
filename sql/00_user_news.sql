-- 在新建的学习数据库中执行。用户、新闻和分类表对应 models/users.py、models/news.py。

CREATE TABLE user (
	id INTEGER NOT NULL COMMENT 'UserID' AUTO_INCREMENT,
	account VARCHAR(32) NOT NULL COMMENT '登录账号',
	phone CHAR(11) COMMENT '手机号',
	password VARCHAR(100) NOT NULL COMMENT '密码哈希（argon2id）',
	nickname VARCHAR(32) NOT NULL COMMENT '昵称' DEFAULT '',
	avatar VARCHAR(255) COMMENT '头像URL',
	email VARCHAR(64) NOT NULL COMMENT '邮箱',
	gender INTEGER COMMENT '性别：0 未知 / 1 男 / 2 女',
	birthday DATE COMMENT '生日',
	signature VARCHAR(255) COMMENT '个性签名',
	status INTEGER NOT NULL COMMENT '状态：1 正常 / 0 禁用' DEFAULT 1,
	last_login_at DATETIME COMMENT '最后登录时间',
	last_login_ip VARCHAR(45) NOT NULL COMMENT '最后登录IP' DEFAULT '',
	created_at DATETIME NOT NULL COMMENT '创建时间' DEFAULT CURRENT_TIMESTAMP,
	updated_at DATETIME NOT NULL COMMENT '更新时间' DEFAULT CURRENT_TIMESTAMP,
	deleted_at DATETIME COMMENT '软删除时间',
	PRIMARY KEY (id),
	UNIQUE (account),
	UNIQUE (phone),
	UNIQUE (email)
)COMMENT='用户表' ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE INDEX `account_UNIQUE` ON user (account);

CREATE INDEX `email_UNIQUE` ON user (email);

CREATE INDEX `phone_UNIQUE` ON user (phone);

CREATE TABLE news_category (
	id INTEGER NOT NULL COMMENT '分类ID' AUTO_INCREMENT,
	name VARCHAR(50) NOT NULL COMMENT '分类名称',
	sort_order INTEGER NOT NULL COMMENT '排序顺序',
	created_at DATETIME NOT NULL COMMENT '创建时间',
	updated_at DATETIME NOT NULL COMMENT '更新时间',
	PRIMARY KEY (id),
	UNIQUE (name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE news (
	id INTEGER NOT NULL COMMENT '新闻ID' AUTO_INCREMENT,
	title VARCHAR(255) NOT NULL COMMENT '新闻标题',
	description VARCHAR(500) COMMENT '新闻简介',
	content TEXT NOT NULL COMMENT '新闻内容',
	image VARCHAR(255) COMMENT '封面图片URL',
	author VARCHAR(50) COMMENT '作者',
	category_id INTEGER NOT NULL COMMENT '分类ID',
	views INTEGER NOT NULL COMMENT '浏览量',
	publish_time DATETIME NOT NULL COMMENT '发布时间',
	created_at DATETIME NOT NULL COMMENT '创建时间',
	updated_at DATETIME NOT NULL COMMENT '更新时间',
	PRIMARY KEY (id),
	FOREIGN KEY(category_id) REFERENCES news_category (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE INDEX fk_news_category_idx ON news (category_id);

CREATE INDEX idx_publish_time ON news (publish_time);
