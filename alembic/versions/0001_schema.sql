CREATE TABLE audit_log (
	id BIGSERIAL NOT NULL, 
	at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	organization_id UUID, 
	actor_id UUID, 
	ip VARCHAR(64), 
	action VARCHAR(80) NOT NULL, 
	entity VARCHAR(80), 
	entity_id VARCHAR(64), 
	before JSONB, 
	after JSONB, 
	PRIMARY KEY (id)
);

CREATE INDEX ix_audit_log_at ON audit_log (at);

CREATE INDEX ix_audit_log_organization_id ON audit_log (organization_id);

CREATE TABLE login_history (
	id UUID NOT NULL, 
	at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	user_id UUID, 
	email VARCHAR(254) NOT NULL, 
	success BOOLEAN NOT NULL, 
	reason VARCHAR(40), 
	ip VARCHAR(64), 
	PRIMARY KEY (id)
);

CREATE INDEX ix_login_history_at ON login_history (at);

CREATE INDEX ix_login_history_user_id ON login_history (user_id);

CREATE TABLE organizations (
	id UUID NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	settings JSONB NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (name)
);

CREATE TABLE permissions (
	code VARCHAR(80) NOT NULL, 
	description VARCHAR(200), 
	PRIMARY KEY (code)
);

CREATE TABLE raw_packets (
	id BIGSERIAL NOT NULL, 
	received_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	remote_addr VARCHAR(64), 
	protocol VARCHAR(30), 
	imei VARCHAR(20), 
	payload_hex TEXT NOT NULL, 
	result VARCHAR(20) NOT NULL, 
	PRIMARY KEY (id)
);

CREATE INDEX ix_raw_packets_imei ON raw_packets (imei);

CREATE INDEX ix_raw_packets_received_at ON raw_packets (received_at);

CREATE TABLE roles (
	code VARCHAR(40) NOT NULL, 
	name VARCHAR(80) NOT NULL, 
	PRIMARY KEY (code)
);

CREATE TABLE drivers (
	id UUID NOT NULL, 
	organization_id UUID NOT NULL, 
	first_name VARCHAR(100) NOT NULL, 
	last_name VARCHAR(100) NOT NULL, 
	phone VARCHAR(20), 
	license_number VARCHAR(50), 
	license_expires_on DATE, 
	status VARCHAR(20) NOT NULL, 
	note TEXT, 
	shift JSONB, 
	archived_at TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id)
);

CREATE INDEX ix_drivers_organization_id ON drivers (organization_id);

CREATE TABLE geofences (
	id UUID NOT NULL, 
	organization_id UUID NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	description TEXT, 
	shape VARCHAR(10) NOT NULL, 
	center_lat FLOAT, 
	center_lon FLOAT, 
	radius_m FLOAT, 
	polygon JSONB, 
	all_vehicles BOOLEAN NOT NULL, 
	hysteresis_m FLOAT NOT NULL, 
	confirm_points INTEGER NOT NULL, 
	schedule JSONB, 
	active BOOLEAN NOT NULL, 
	archived_at TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id)
);

CREATE INDEX ix_geofences_organization_id ON geofences (organization_id);

CREATE TABLE notification_rules (
	id UUID NOT NULL, 
	organization_id UUID NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	kind VARCHAR(30) NOT NULL, 
	enabled BOOLEAN NOT NULL, 
	params JSONB NOT NULL, 
	channels JSONB NOT NULL, 
	roles JSONB NOT NULL, 
	vehicle_ids JSONB NOT NULL, 
	cooldown_s INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id)
);

CREATE INDEX ix_notification_rules_organization_id ON notification_rules (organization_id);

CREATE TABLE role_permissions (
	role_code VARCHAR(40) NOT NULL, 
	permission_code VARCHAR(80) NOT NULL, 
	PRIMARY KEY (role_code, permission_code), 
	FOREIGN KEY(role_code) REFERENCES roles (code), 
	FOREIGN KEY(permission_code) REFERENCES permissions (code)
);

CREATE TABLE users (
	id UUID NOT NULL, 
	organization_id UUID, 
	email VARCHAR(254) NOT NULL, 
	password_hash VARCHAR(255) NOT NULL, 
	full_name VARCHAR(200) NOT NULL, 
	role_code VARCHAR(40) NOT NULL, 
	is_active BOOLEAN NOT NULL, 
	failed_logins INTEGER NOT NULL, 
	locked_until TIMESTAMP WITH TIME ZONE, 
	mfa_enabled BOOLEAN NOT NULL, 
	mfa_secret VARCHAR(200), 
	telegram_chat_id VARCHAR(32), 
	phone VARCHAR(20), 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id), 
	UNIQUE (email), 
	FOREIGN KEY(role_code) REFERENCES roles (code)
);

CREATE INDEX ix_users_organization_id ON users (organization_id);

CREATE TABLE vehicles (
	id UUID NOT NULL, 
	organization_id UUID NOT NULL, 
	plate_number VARCHAR(20) NOT NULL, 
	name VARCHAR(100), 
	brand VARCHAR(50), 
	model VARCHAR(50), 
	year INTEGER, 
	vehicle_type VARCHAR(50), 
	vin VARCHAR(17), 
	odometer_km FLOAT, 
	fuel_type VARCHAR(20), 
	tank_capacity_l FLOAT, 
	status VARCHAR(20) NOT NULL, 
	note TEXT, 
	archived_at TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (organization_id, plate_number), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id)
);

CREATE INDEX ix_vehicles_organization_id ON vehicles (organization_id);

CREATE TABLE devices (
	id UUID NOT NULL, 
	organization_id UUID NOT NULL, 
	imei VARCHAR(20) NOT NULL, 
	model VARCHAR(100), 
	manufacturer VARCHAR(100), 
	protocol VARCHAR(30), 
	firmware VARCHAR(50), 
	config JSONB NOT NULL, 
	vehicle_id UUID, 
	status VARCHAR(20) NOT NULL, 
	last_seen_at TIMESTAMP WITH TIME ZONE, 
	last_lat FLOAT, 
	last_lon FLOAT, 
	last_gps_time TIMESTAMP WITH TIME ZONE, 
	last_speed_kmh FLOAT, 
	last_heading FLOAT, 
	last_ignition BOOLEAN, 
	last_satellites INTEGER, 
	stationary_since TIMESTAMP WITH TIME ZONE, 
	event_state JSONB, 
	archived_at TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id), 
	UNIQUE (imei), 
	UNIQUE (vehicle_id), 
	FOREIGN KEY(vehicle_id) REFERENCES vehicles (id)
);

CREATE INDEX ix_devices_organization_id ON devices (organization_id);

CREATE TABLE driver_assignments (
	id UUID NOT NULL, 
	organization_id UUID NOT NULL, 
	driver_id UUID NOT NULL, 
	vehicle_id UUID NOT NULL, 
	valid_from TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	valid_to TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id), 
	FOREIGN KEY(driver_id) REFERENCES drivers (id), 
	FOREIGN KEY(vehicle_id) REFERENCES vehicles (id)
);

CREATE INDEX ix_driver_assignments_driver_id ON driver_assignments (driver_id);

CREATE INDEX ix_driver_assignments_organization_id ON driver_assignments (organization_id);

CREATE INDEX ix_driver_assignments_vehicle_id ON driver_assignments (vehicle_id);

CREATE TABLE events (
	id UUID NOT NULL, 
	organization_id UUID NOT NULL, 
	vehicle_id UUID NOT NULL, 
	kind VARCHAR(30) NOT NULL, 
	at TIMESTAMP WITH TIME ZONE NOT NULL, 
	lat FLOAT, 
	lon FLOAT, 
	data JSONB, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id), 
	FOREIGN KEY(vehicle_id) REFERENCES vehicles (id)
);

CREATE INDEX ix_events_org_at ON events (organization_id, at);

CREATE INDEX ix_events_organization_id ON events (organization_id);

CREATE TABLE fuel_sensors (
	id UUID NOT NULL, 
	organization_id UUID NOT NULL, 
	vehicle_id UUID NOT NULL, 
	source VARCHAR(20) NOT NULL, 
	tank_capacity_l FLOAT, 
	calibration JSONB NOT NULL, 
	smoothing INTEGER NOT NULL, 
	refuel_min_l FLOAT NOT NULL, 
	drain_min_l FLOAT NOT NULL, 
	norm_l_per_100km FLOAT, 
	overuse_pct FLOAT NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id), 
	UNIQUE (vehicle_id), 
	FOREIGN KEY(vehicle_id) REFERENCES vehicles (id)
);

CREATE INDEX ix_fuel_sensors_organization_id ON fuel_sensors (organization_id);

CREATE TABLE geofence_events (
	id UUID NOT NULL, 
	organization_id UUID NOT NULL, 
	geofence_id UUID NOT NULL, 
	vehicle_id UUID NOT NULL, 
	kind VARCHAR(10) NOT NULL, 
	at TIMESTAMP WITH TIME ZONE NOT NULL, 
	lat FLOAT NOT NULL, 
	lon FLOAT NOT NULL, 
	duration_s INTEGER, 
	in_schedule BOOLEAN NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id), 
	FOREIGN KEY(geofence_id) REFERENCES geofences (id), 
	FOREIGN KEY(vehicle_id) REFERENCES vehicles (id)
);

CREATE INDEX ix_geofence_events_organization_id ON geofence_events (organization_id);

CREATE INDEX ix_gfe_geofence_at ON geofence_events (geofence_id, at);

CREATE TABLE geofence_states (
	geofence_id UUID NOT NULL, 
	vehicle_id UUID NOT NULL, 
	organization_id UUID NOT NULL, 
	inside BOOLEAN NOT NULL, 
	since TIMESTAMP WITH TIME ZONE NOT NULL, 
	pending_inside BOOLEAN, 
	pending_count INTEGER NOT NULL, 
	pending_first_at TIMESTAMP WITH TIME ZONE, 
	pending_lat FLOAT, 
	pending_lon FLOAT, 
	last_point_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (geofence_id, vehicle_id), 
	FOREIGN KEY(geofence_id) REFERENCES geofences (id), 
	FOREIGN KEY(vehicle_id) REFERENCES vehicles (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id)
);

CREATE INDEX ix_geofence_states_organization_id ON geofence_states (organization_id);

CREATE TABLE geofence_vehicles (
	geofence_id UUID NOT NULL, 
	vehicle_id UUID NOT NULL, 
	organization_id UUID NOT NULL, 
	PRIMARY KEY (geofence_id, vehicle_id), 
	FOREIGN KEY(geofence_id) REFERENCES geofences (id), 
	FOREIGN KEY(vehicle_id) REFERENCES vehicles (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id)
);

CREATE INDEX ix_geofence_vehicles_organization_id ON geofence_vehicles (organization_id);

CREATE TABLE maintenance_records (
	id UUID NOT NULL, 
	organization_id UUID NOT NULL, 
	vehicle_id UUID NOT NULL, 
	kind VARCHAR(20) NOT NULL, 
	performed_on DATE NOT NULL, 
	odometer_km FLOAT, 
	description TEXT NOT NULL, 
	cost FLOAT, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id), 
	FOREIGN KEY(vehicle_id) REFERENCES vehicles (id)
);

CREATE INDEX ix_maintenance_records_organization_id ON maintenance_records (organization_id);

CREATE INDEX ix_maintenance_records_vehicle_id ON maintenance_records (vehicle_id);

CREATE TABLE notifications (
	id UUID NOT NULL, 
	organization_id UUID NOT NULL, 
	user_id UUID NOT NULL, 
	rule_id UUID, 
	vehicle_id UUID, 
	kind VARCHAR(30) NOT NULL, 
	title VARCHAR(200) NOT NULL, 
	body TEXT NOT NULL, 
	event_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	read_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id), 
	FOREIGN KEY(user_id) REFERENCES users (id), 
	FOREIGN KEY(rule_id) REFERENCES notification_rules (id), 
	FOREIGN KEY(vehicle_id) REFERENCES vehicles (id)
);

CREATE INDEX ix_notif_user_created ON notifications (user_id, created_at);

CREATE INDEX ix_notifications_organization_id ON notifications (organization_id);

CREATE TABLE password_resets (
	id UUID NOT NULL, 
	user_id UUID NOT NULL, 
	token_hash VARCHAR(64) NOT NULL, 
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	used BOOLEAN NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id), 
	UNIQUE (token_hash)
);

CREATE INDEX ix_password_resets_user_id ON password_resets (user_id);

CREATE TABLE report_jobs (
	id UUID NOT NULL, 
	organization_id UUID NOT NULL, 
	user_id UUID NOT NULL, 
	kind VARCHAR(20) NOT NULL, 
	format VARCHAR(5) NOT NULL, 
	params JSONB NOT NULL, 
	status VARCHAR(10) NOT NULL, 
	error VARCHAR(300), 
	file_name VARCHAR(120), 
	file_path VARCHAR(300), 
	size_bytes INTEGER, 
	row_count INTEGER, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	started_at TIMESTAMP WITH TIME ZONE, 
	finished_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id), 
	FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE INDEX ix_report_jobs_org_created ON report_jobs (organization_id, created_at);

CREATE INDEX ix_report_jobs_organization_id ON report_jobs (organization_id);

CREATE TABLE stops (
	id UUID NOT NULL, 
	organization_id UUID NOT NULL, 
	vehicle_id UUID NOT NULL, 
	day DATE NOT NULL, 
	arrived_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	departed_at TIMESTAMP WITH TIME ZONE, 
	duration_s INTEGER NOT NULL, 
	lat FLOAT NOT NULL, 
	lon FLOAT NOT NULL, 
	ignition_on BOOLEAN, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id), 
	FOREIGN KEY(vehicle_id) REFERENCES vehicles (id)
);

CREATE INDEX ix_stops_organization_id ON stops (organization_id);

CREATE INDEX ix_stops_vehicle_arrived ON stops (vehicle_id, arrived_at);

CREATE TABLE trip_builds (
	id UUID NOT NULL, 
	organization_id UUID NOT NULL, 
	vehicle_id UUID NOT NULL, 
	day DATE NOT NULL, 
	built_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	rules_hash VARCHAR(16) NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (vehicle_id, day), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id), 
	FOREIGN KEY(vehicle_id) REFERENCES vehicles (id)
);

CREATE INDEX ix_trip_builds_organization_id ON trip_builds (organization_id);

CREATE TABLE trips (
	id UUID NOT NULL, 
	organization_id UUID NOT NULL, 
	vehicle_id UUID NOT NULL, 
	driver_id UUID, 
	day DATE NOT NULL, 
	started_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	ended_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	start_lat FLOAT NOT NULL, 
	start_lon FLOAT NOT NULL, 
	end_lat FLOAT NOT NULL, 
	end_lon FLOAT NOT NULL, 
	distance_km FLOAT NOT NULL, 
	duration_s INTEGER NOT NULL, 
	moving_s INTEGER NOT NULL, 
	max_speed_kmh FLOAT, 
	avg_speed_kmh FLOAT, 
	stops_count INTEGER NOT NULL, 
	in_progress BOOLEAN NOT NULL, 
	incomplete BOOLEAN NOT NULL, 
	point_count INTEGER NOT NULL, 
	computed_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id), 
	FOREIGN KEY(vehicle_id) REFERENCES vehicles (id), 
	FOREIGN KEY(driver_id) REFERENCES drivers (id)
);

CREATE INDEX ix_trips_organization_id ON trips (organization_id);

CREATE INDEX ix_trips_vehicle_start ON trips (vehicle_id, started_at);

CREATE TABLE user_sessions (
	id UUID NOT NULL, 
	user_id UUID NOT NULL, 
	family_id UUID NOT NULL, 
	token_hash VARCHAR(64) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	used BOOLEAN NOT NULL, 
	revoked BOOLEAN NOT NULL, 
	ip VARCHAR(64), 
	user_agent VARCHAR(300), 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id), 
	UNIQUE (token_hash)
);

CREATE INDEX ix_user_sessions_family_id ON user_sessions (family_id);

CREATE INDEX ix_user_sessions_user_id ON user_sessions (user_id);

CREATE TABLE vehicle_documents (
	id UUID NOT NULL, 
	organization_id UUID NOT NULL, 
	vehicle_id UUID NOT NULL, 
	doc_type VARCHAR(30) NOT NULL, 
	number VARCHAR(60), 
	issued_on DATE, 
	expires_on DATE, 
	note TEXT, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id), 
	FOREIGN KEY(vehicle_id) REFERENCES vehicles (id)
);

CREATE INDEX ix_vehicle_documents_organization_id ON vehicle_documents (organization_id);

CREATE INDEX ix_vehicle_documents_vehicle_id ON vehicle_documents (vehicle_id);

CREATE TABLE device_assignments (
	id UUID NOT NULL, 
	organization_id UUID NOT NULL, 
	device_id UUID NOT NULL, 
	vehicle_id UUID NOT NULL, 
	valid_from TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	valid_to TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id), 
	FOREIGN KEY(device_id) REFERENCES devices (id), 
	FOREIGN KEY(vehicle_id) REFERENCES vehicles (id)
);

CREATE INDEX ix_device_assignments_device_id ON device_assignments (device_id);

CREATE INDEX ix_device_assignments_organization_id ON device_assignments (organization_id);

CREATE INDEX ix_device_assignments_vehicle_id ON device_assignments (vehicle_id);

CREATE TABLE notification_deliveries (
	id UUID NOT NULL, 
	organization_id UUID NOT NULL, 
	notification_id UUID NOT NULL, 
	channel VARCHAR(10) NOT NULL, 
	status VARCHAR(10) NOT NULL, 
	detail VARCHAR(300), 
	attempts INTEGER NOT NULL, 
	next_attempt_at TIMESTAMP WITH TIME ZONE, 
	sent_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id), 
	UNIQUE (notification_id, channel), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id), 
	FOREIGN KEY(notification_id) REFERENCES notifications (id)
);

CREATE INDEX ix_notification_deliveries_notification_id ON notification_deliveries (notification_id);

CREATE INDEX ix_notification_deliveries_organization_id ON notification_deliveries (organization_id);
