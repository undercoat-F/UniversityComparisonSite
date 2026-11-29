# クロールの重複除外（DedupStore）に使う Valkey。ElastiCache Serverless は一時停止できないため、
# クロールしない間は valkey_enabled = false で削除する（作り直すとエンドポイントが変わるので .env の REDIS_URL も更新する）
resource "aws_elasticache_serverless_cache" "valkey" {
  count  = var.valkey_enabled ? 1 : 0
  name   = "universitycomparisoncache" # AWSコンソールで付けたキャッシュ名
  engine = "valkey"                    # エンジン名 (valkey または redis)

  security_group_ids = [aws_security_group.valkey_sg[0].id]
}

resource "aws_security_group" "valkey_sg" {
  count       = var.valkey_enabled ? 1 : 0
  name        = "university-comparison-valkey-sg"
  description = "Security group for Valkey serverless cache"
  vpc_id      = var.vpc_id

  # インバウンド: crawler EC2 からの 6379 (Valkey/Redis) 通信のみ許可
  ingress {
    from_port       = 6379
    to_port         = 6379
    protocol        = "tcp"
    security_groups = [aws_security_group.crawler.id] # EC2のSGをソースに指定
    description     = "Allow Valkey traffic from crawler EC2 instances"
  }

  # アウトバウンド: 全許可
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = {
    Name = "UniversityComparison-Valkey-SG"
  }
}

# count を付けたので、state の中の住所を [0] に移す（作り直さない）
moved {
  from = aws_elasticache_serverless_cache.valkey
  to   = aws_elasticache_serverless_cache.valkey[0]
}

moved {
  from = aws_security_group.valkey_sg
  to   = aws_security_group.valkey_sg[0]
}
