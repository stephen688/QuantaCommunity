CREATE TABLE tb_content (
    content_id BIGINT PRIMARY KEY,
    content_type INT,
    title VARCHAR(255),
    content TEXT,
    audit_status INT DEFAULT 0,
    is_deleted INT DEFAULT 0,
    create_time DATETIME,
    update_time DATETIME
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE tb_question_answer (
    answer_id BIGINT PRIMARY KEY,
    question_id BIGINT,
    user_id BIGINT,
    content TEXT,
    is_accepted INT DEFAULT 0,
    audit_status INT DEFAULT 0,
    is_deleted INT DEFAULT 0,
    create_time DATETIME,
    update_time DATETIME
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE tb_bot_policy_doc (
    id BIGINT PRIMARY KEY,
    doc_id VARCHAR(64) NOT NULL,
    title VARCHAR(200) NOT NULL,
    content TEXT NOT NULL,
    is_deleted INT DEFAULT 0,
    create_time DATETIME DEFAULT CURRENT_TIMESTAMP,
    update_time DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE tb_content_comment (
    comment_id BIGINT PRIMARY KEY,
    content_id BIGINT NOT NULL,
    answer_id BIGINT,
    audit_status INT DEFAULT 0,
    is_deleted INT DEFAULT 0,
    create_time DATETIME
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
