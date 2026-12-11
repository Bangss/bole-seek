-- PostgreSQL latest schema. Author: Shanzp.

-- Run on an empty database. Maintain this file when tables change.

CREATE TABLE jobs (
	title VARCHAR(180) NOT NULL, 
	company VARCHAR(180) NOT NULL, 
	url VARCHAR(2048) NOT NULL, 
	email VARCHAR(254) NOT NULL, 
	latest_number INTEGER NOT NULL, 
	id VARCHAR(32) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id)
);

CREATE TABLE resume_sources (
	name VARCHAR(250) NOT NULL, 
	kind VARCHAR(12) NOT NULL, 
	file_key VARCHAR(32), 
	raw_text TEXT NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	preview JSON NOT NULL, 
	id VARCHAR(32) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id)
);

CREATE TABLE job_revisions (
	job_id VARCHAR(32) NOT NULL, 
	number INTEGER NOT NULL, 
	jd TEXT NOT NULL, 
	id VARCHAR(32) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (job_id, number), 
	FOREIGN KEY(job_id) REFERENCES jobs (id) ON DELETE CASCADE
);

CREATE INDEX ix_job_revisions_job_id ON job_revisions (job_id);

CREATE TABLE resume_versions (
	source_id VARCHAR(32) NOT NULL, 
	parent_id VARCHAR(32), 
	job_revision_id VARCHAR(32), 
	title VARCHAR(180) NOT NULL, 
	content JSON NOT NULL, 
	id VARCHAR(32) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(source_id) REFERENCES resume_sources (id) ON DELETE CASCADE, 
	FOREIGN KEY(parent_id) REFERENCES resume_versions (id), 
	FOREIGN KEY(job_revision_id) REFERENCES job_revisions (id)
);

CREATE INDEX ix_resume_versions_job_revision_id ON resume_versions (job_revision_id);

CREATE INDEX ix_resume_versions_parent_id ON resume_versions (parent_id);

CREATE INDEX ix_resume_versions_source_id ON resume_versions (source_id);

CREATE TABLE applications (
	job_revision_id VARCHAR(32) NOT NULL, 
	resume_version_id VARCHAR(32) NOT NULL, 
	job_title VARCHAR(180) NOT NULL, 
	company VARCHAR(180) NOT NULL, 
	recipient VARCHAR(254) NOT NULL, 
	subject VARCHAR(300) NOT NULL, 
	body TEXT NOT NULL, 
	format VARCHAR(5) NOT NULL, 
	channel VARCHAR(12) NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	revision INTEGER NOT NULL, 
	preview JSON, 
	attachment BYTEA, 
	submitted_at TIMESTAMP WITH TIME ZONE, 
	note TEXT NOT NULL, 
	id VARCHAR(32) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(job_revision_id) REFERENCES job_revisions (id), 
	FOREIGN KEY(resume_version_id) REFERENCES resume_versions (id)
);

CREATE INDEX ix_applications_job_revision_id ON applications (job_revision_id);

CREATE INDEX ix_applications_resume_version_id ON applications (resume_version_id);

CREATE TABLE resume_optimizations (
	resume_version_id VARCHAR(32) NOT NULL, 
	job_revision_id VARCHAR(32) NOT NULL, 
	result JSON NOT NULL, 
	model VARCHAR(180) NOT NULL, 
	prompt_version VARCHAR(30) NOT NULL, 
	id VARCHAR(32) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(resume_version_id) REFERENCES resume_versions (id) ON DELETE CASCADE, 
	FOREIGN KEY(job_revision_id) REFERENCES job_revisions (id) ON DELETE CASCADE
);

CREATE INDEX ix_resume_optimizations_job_revision_id ON resume_optimizations (job_revision_id);

CREATE INDEX ix_resume_optimizations_resume_version_id ON resume_optimizations (resume_version_id);

CREATE TABLE application_send_attempts (
	application_id VARCHAR(32) NOT NULL, 
	request_key VARCHAR(80) NOT NULL, 
	fingerprint VARCHAR(64) NOT NULL, 
	snapshot JSON NOT NULL, 
	attachment BYTEA NOT NULL, 
	message_id VARCHAR(120) NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	result VARCHAR(250) NOT NULL, 
	finished_at TIMESTAMP WITH TIME ZONE, 
	id VARCHAR(32) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (application_id, request_key), 
	FOREIGN KEY(application_id) REFERENCES applications (id) ON DELETE CASCADE
);

CREATE INDEX ix_application_send_attempts_application_id ON application_send_attempts (application_id);

CREATE TABLE interviews (
	job_revision_id VARCHAR(32) NOT NULL, 
	resume_version_id VARCHAR(32) NOT NULL, 
	application_id VARCHAR(32), 
	source VARCHAR(12) NOT NULL, 
	notes TEXT NOT NULL, 
	id VARCHAR(32) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(job_revision_id) REFERENCES job_revisions (id), 
	FOREIGN KEY(resume_version_id) REFERENCES resume_versions (id), 
	FOREIGN KEY(application_id) REFERENCES applications (id)
);

CREATE INDEX ix_interviews_application_id ON interviews (application_id);

CREATE INDEX ix_interviews_job_revision_id ON interviews (job_revision_id);

CREATE INDEX ix_interviews_resume_version_id ON interviews (resume_version_id);

CREATE TABLE interview_reports (
	interview_id VARCHAR(32) NOT NULL, 
	model VARCHAR(180) NOT NULL, 
	rubric VARCHAR(30) NOT NULL, 
	prompt_version VARCHAR(30) NOT NULL, 
	status VARCHAR(15) NOT NULL, 
	result JSON, 
	id VARCHAR(32) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(interview_id) REFERENCES interviews (id) ON DELETE CASCADE
);

CREATE INDEX ix_interview_reports_interview_id ON interview_reports (interview_id);

CREATE TABLE interview_turns (
	interview_id VARCHAR(32) NOT NULL, 
	position INTEGER NOT NULL, 
	question TEXT NOT NULL, 
	answer TEXT NOT NULL, 
	id VARCHAR(32) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (interview_id, position), 
	FOREIGN KEY(interview_id) REFERENCES interviews (id) ON DELETE CASCADE
);

CREATE INDEX ix_interview_turns_interview_id ON interview_turns (interview_id);
