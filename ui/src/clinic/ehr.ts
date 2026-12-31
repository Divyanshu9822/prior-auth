export type Kind = "standard" | "oracle";

export interface Wiring {
  kind: Kind;
  url: string;
  token_url: string;
  client_id: string;
  group: string;
  patients: string[];
}

export interface Look {
  outcome: string;
  at: string;
}

export interface PublicKey {
  created_at: string;
  public: Record<string, unknown>;
}

export interface Connection {
  kind: Kind | "simulated" | null;
  address: string;
  source: "screen" | "server" | null;
  status: "not_set_up" | "not_tested" | "connected" | "not_connected";
  testing: "waiting" | "running" | null;
  testing_new: boolean;
  test: Look | null;
  orders: Look | null;
  settings: Wiring | null;
  refused: { outcome: string; settings: Wiring } | null;
  key: PublicKey | null;
  has_server_connection: boolean;
  /** When it has any, the only hosts this server may connect to. */
  hosts: string[];
}

export const KEY = ["clinic", "ehr"];
