-- 每次占位的内部归属；NULL 表示无法证明提交原子性的旧版本占位。
ALTER TABLE idempotency_records ADD COLUMN attempt_token TEXT;
