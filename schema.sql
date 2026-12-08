-- Amazon Product Media Extractor: PostgreSQL schema
-- Generated from app/models.py. The API also runs create_all() at startup, so this file is optional.

CREATE TABLE IF NOT EXISTS workspaces (
	id VARCHAR(36) NOT NULL, 
	secret_hash VARCHAR(128) NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	owner_user_id VARCHAR(64), 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	last_seen_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id)
);


CREATE TABLE IF NOT EXISTS batches (
	id VARCHAR(36) NOT NULL, 
	workspace_id VARCHAR(36) NOT NULL, 
	name VARCHAR(300) NOT NULL, 
	source VARCHAR(20) NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	finished_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(workspace_id) REFERENCES workspaces (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_batches_workspace_id ON batches (workspace_id);

CREATE TABLE IF NOT EXISTS export_jobs (
	id VARCHAR(36) NOT NULL, 
	workspace_id VARCHAR(36) NOT NULL, 
	preset VARCHAR(40) NOT NULL, 
	options JSON NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	progress FLOAT NOT NULL, 
	storage_key TEXT, 
	filename VARCHAR(300), 
	bytes BIGINT, 
	file_count INTEGER, 
	error TEXT, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	finished_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(workspace_id) REFERENCES workspaces (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_export_jobs_workspace_id ON export_jobs (workspace_id);

CREATE TABLE IF NOT EXISTS products (
	id VARCHAR(36) NOT NULL, 
	workspace_id VARCHAR(36) NOT NULL, 
	marketplace VARCHAR(10) NOT NULL, 
	domain VARCHAR(40) NOT NULL, 
	asin VARCHAR(10) NOT NULL, 
	url TEXT NOT NULL, 
	title TEXT, 
	brand VARCHAR(300), 
	currency VARCHAR(8), 
	price_current FLOAT, 
	price_original FLOAT, 
	price_text VARCHAR(60), 
	price_original_text VARCHAR(60), 
	description TEXT, 
	bullets JSON NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	error_code VARCHAR(40), 
	error_message TEXT, 
	warnings JSON NOT NULL, 
	data_source VARCHAR(30), 
	attempts INTEGER NOT NULL, 
	primary_asset_id VARCHAR(36), 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	extracted_at TIMESTAMP WITH TIME ZONE, 
	processing_started_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_product_ws_market_asin UNIQUE (workspace_id, marketplace, asin), 
	FOREIGN KEY(workspace_id) REFERENCES workspaces (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_products_asin ON products (asin);
CREATE INDEX IF NOT EXISTS ix_products_workspace_id ON products (workspace_id);

CREATE TABLE IF NOT EXISTS assets (
	id VARCHAR(36) NOT NULL, 
	product_id VARCHAR(36) NOT NULL, 
	kind VARCHAR(10) NOT NULL, 
	section VARCHAR(20) NOT NULL, 
	category VARCHAR(20) NOT NULL, 
	auto_category VARCHAR(20), 
	source_url TEXT NOT NULL, 
	original_url TEXT NOT NULL, 
	storage_key TEXT, 
	thumb_key TEXT, 
	content_type VARCHAR(80), 
	file_ext VARCHAR(10), 
	width INTEGER, 
	height INTEGER, 
	bytes BIGINT, 
	sha256 VARCHAR(64), 
	dhash VARCHAR(16), 
	duplicate_of_id VARCHAR(36), 
	position INTEGER NOT NULL, 
	selected BOOLEAN NOT NULL, 
	custom_name VARCHAR(200), 
	status VARCHAR(20) NOT NULL, 
	error TEXT, 
	meta JSON NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_assets_product_id ON assets (product_id);
CREATE INDEX IF NOT EXISTS ix_assets_sha256 ON assets (sha256);
CREATE INDEX IF NOT EXISTS ix_assets_product_position ON assets (product_id, position);

CREATE TABLE IF NOT EXISTS batch_items (
	id VARCHAR(36) NOT NULL, 
	batch_id VARCHAR(36) NOT NULL, 
	product_id VARCHAR(36) NOT NULL, 
	input_url TEXT NOT NULL, 
	position INTEGER NOT NULL, 
	reused BOOLEAN NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(batch_id) REFERENCES batches (id) ON DELETE CASCADE, 
	FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_batch_items_batch_id ON batch_items (batch_id);
CREATE INDEX IF NOT EXISTS ix_batch_items_product_id ON batch_items (product_id);

