export interface Page<T> { items: T[]; total: number; page: number; page_size: number }
export interface Vehicle {
  id: string; plate_number: string; name: string | null; brand: string | null; model: string | null; year: number | null;
  vehicle_type: string | null; vin: string | null; odometer_km: number | null; status: string; note: string | null;
  archived_at: string | null; driver_id: string | null; driver_name: string | null;
}
export interface Driver {
  id: string; first_name: string; last_name: string; phone: string | null; license_number: string | null;
  license_expires_on: string | null; status: string; note: string | null; archived_at: string | null;
  vehicle_id: string | null; vehicle_plate: string | null;
}
export interface VDoc { id: string; doc_type: string; number: string | null; issued_on: string | null; expires_on: string | null; note: string | null }
export interface Maint { id: string; kind: string; performed_on: string; odometer_km: number | null; description: string; cost: number | null }
export interface Device {
  id: string; imei: string; model: string | null; manufacturer: string | null; protocol: string | null; firmware: string | null;
  config: Record<string, unknown>; status: string; vehicle_id: string | null; sim_card_id: string | null;
  last_seen_at: string | null; last_lat: number | null; last_lon: number | null; last_gps_time: string | null;
  archived_at: string | null; connection_status: "online" | "stale" | "offline"; vehicle_plate: string | null; sim_phone: string | null;
}
export interface Sim {
  id: string; phone: string; iccid: string | null; operator: string | null; tariff: string | null; status: string;
  activated_on: string | null; expires_on: string | null; note: string | null; archived_at: string | null;
  device_id: string | null; device_imei: string | null;
}
export interface Diagnostics {
  connection_status: string; last_seen_at: string | null; seconds_since_last_seen: number | null;
  last_lat: number | null; last_lon: number | null; last_gps_time: string | null; protocol: string | null; protocol_verified: boolean;
  packets_24h: Record<string, number>; recent_packets: { received_at: string; result: string; remote_addr: string | null; payload_hex: string }[];
  has_packet_data: boolean;
}
export interface Trip {
  id: string; vehicle_id: string; driver_id: string | null; day: string; started_at: string; ended_at: string;
  start_lat: number; start_lon: number; end_lat: number; end_lon: number; distance_km: number; duration_s: number; moving_s: number;
  max_speed_kmh: number | null; avg_speed_kmh: number | null; stops_count: number; in_progress: boolean; incomplete: boolean;
  vehicle_plate: string | null; driver_name: string | null;
}
export interface StopRec { id: string; arrived_at: string; departed_at: string | null; duration_s: number; lat: number; lon: number; ignition_on: boolean | null }
export interface RouteData {
  vehicle_id: string; plate_number: string; date_from: string; date_to: string; total_points: number; simplified: boolean;
  points: [number, number, string, number | null][]; trips: Trip[]; stops: StopRec[];
  summary: { distance_km: number; trips_count: number; moving_s: number; stopped_s: number; stops_count: number; max_speed_kmh: number | null; avg_speed_kmh: number | null };
}
export interface TripRules { rules: Record<string, number>; limits: Record<string, [number, number]> }
export interface Geofence {
  id: string; name: string; description: string | null; shape: "circle" | "polygon"; center_lat: number | null; center_lon: number | null;
  radius_m: number | null; polygon: [number, number][] | null; all_vehicles: boolean; hysteresis_m: number; confirm_points: number;
  schedule: { days: number[] | null; from: string; to: string } | null; active: boolean; archived_at: string | null; vehicle_ids: string[];
}
export interface Notif { id: string; kind: string; title: string; body: string; vehicle_id: string | null; event_at: string; created_at: string; read_at: string | null }
export interface RuleKind { kind: string; label: string; implemented: boolean; note: string | null; params: Record<string, { min: number; max: number; default: number }>; geofence_filter: boolean }
export interface Rule { id: string; name: string; kind: string; enabled: boolean; params: Record<string, unknown>; channels: string[]; roles: string[]; vehicle_ids: string[]; cooldown_s: number }
export interface ChannelInfo { channels: { channel: string; available: boolean; note: string | null }[]; my_telegram_chat_id_set: boolean }
export interface ReportKind { kind: string; label: string; implemented: boolean; note?: string; needs: string[]; optional?: string[] }
export interface ReportJob { id: string; kind: string; format: string; params: Record<string, string>; status: "queued" | "running" | "done" | "failed" | "expired";
  error: string | null; file_name: string | null; size_bytes: number | null; row_count: number | null; created_at: string; finished_at: string | null }
export interface Overview {
  date_from: string; date_to: string;
  totals: { distance_km: number; trips: number; moving_s: number; work_s: number; idle_s: number; stopped_s: number; stops: number; speeding: number;
    max_speed: number | null; avg_speed: number | null; moving_pct: number | null; active_vehicles: number; vehicles: number };
  days: { date: string; distance_km: number; trips: number }[];
  vehicles: { vehicle_id: string; plate_number: string; name: string | null; distance_km: number; trips: number; moving_s: number; work_s: number; idle_s: number;
    moving_pct: number | null; active_days: number; active_days_pct: number; max_speed: number | null; speeding: number }[];
  drivers: { driver_id: string | null; name: string; distance_km: number; trips: number; moving_s: number; max_speed: number | null; speeding: number }[];
  devices_attention: { imei: string; plate_number: string | null; status: string; last_seen_at: string | null }[];
  geofences: { geofence_id: string; name: string; visits: number; inside_s: number }[];
  fuel: { available: boolean; note: string }; speeding_note: string;
}
