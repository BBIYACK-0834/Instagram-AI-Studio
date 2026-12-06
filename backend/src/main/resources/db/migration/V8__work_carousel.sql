ALTER TABLE studio_work_images ADD COLUMN page smallint NOT NULL DEFAULT 1 CHECK (page BETWEEN 1 AND 10);
ALTER TABLE studio_work_images DROP CONSTRAINT studio_work_images_pkey;
ALTER TABLE studio_work_images ADD PRIMARY KEY (run_id, page);
