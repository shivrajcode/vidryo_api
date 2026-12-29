
import { useEffect, useRef, useState, type FormEvent } from "react";import { usePageTitle } from "../components/AppShell";
import { api } from "../lib/api";
import { useMe } from "../lib/auth";

interface TransportRoute {
  id: string;
  name: string;
  vehicle_number: string | null;
  driver_name: string | null;
  is_active: boolean;
}

interface TransportStaff {
  id: string;
  full_name: string;
  designation: string;
  department: string;
}

interface RegisteredGPSDevice {
  id: string;
  school_id: string;
  device_type: "gps_tracker" | "driver_phone";
  device_name: string;
  route_id: string | null;
  staff_member_id: string | null;
  is_active: boolean;
  last_seen_at: string | null;
  created_at: string;
}

interface TransportDriverAssignment {
  id: string;
  school_id: string;
  route_id: string;
  staff_member_id: string;
  device_id: string;
  starts_at: string;
  ends_at: string | null;
  created_by: string;
  ended_by: string | null;
  created_at: string;
}

interface GPSDeviceRegistrationResponse {
  device: RegisteredGPSDevice;
  device_token: string;
  token_warning: string;
}

interface GPSLocation {
  id: number;
  lat: number;
  lng: number;
  speed_kmh: number | null;
  recorded_at: string;
}

const styles = {
  page: {
    maxWidth: 1200,
    margin: "0 auto",
    padding: "24px 20px 48px",
    color: "var(--text)",
  } as const,
  muted: {
    color: "var(--muted)",
    fontSize: 14,
  } as const,
  card: {
    background: "var(--surface)",
    border: "1px solid var(--border)",
    borderRadius: 14,
    padding: 20,
    minWidth: 0,
  } as const,
  field: {
    width: "100%",
    maxWidth: 440,
    padding: "11px 12px",
    border: "1px solid var(--border)",
    borderRadius: 8,
    background: "var(--surface)",
    color: "var(--text)",
    boxSizing: "border-box" as const,
  },
  button: {
    padding: "11px 17px",
    borderRadius: 8,
    border: "1px solid var(--border)",
    cursor: "pointer",
    fontWeight: 600,
  } as const,
};

export default function Transport() {
  usePageTitle("Transport Assistant");
  const me = useMe();

  const [routes, setRoutes] = useState<TransportRoute[]>([]);
  const [transportStaff, setTransportStaff] = useState<TransportStaff[]>([]);
  const [loadingTransportStaff, setLoadingTransportStaff] = useState(false);
  const [selectedDriver, setSelectedDriver] = useState("");
  const [phoneDeviceName, setPhoneDeviceName] = useState("Driver Android Phone");
  const [registeredPhoneDevice, setRegisteredPhoneDevice] =
    useState<RegisteredGPSDevice | null>(null);
  const [phoneDeviceToken, setPhoneDeviceToken] = useState("");
  const [phoneRegistering, setPhoneRegistering] = useState(false);
  const [phoneCopied, setPhoneCopied] = useState(false);
  const [driverPhones, setDriverPhones] = useState<RegisteredGPSDevice[]>([]);
  const [driverAssignments, setDriverAssignments] = useState<
    TransportDriverAssignment[]
  >([]);
  const [selectedPhone, setSelectedPhone] = useState("");
  const [assignmentLoading, setAssignmentLoading] = useState(false);
  const [assignmentSubmitting, setAssignmentSubmitting] = useState(false);
  const [selectedRoute, setSelectedRoute] = useState("");
  const [deviceName, setDeviceName] = useState("Kirtipur Demo Bus GPS");

  const [loading, setLoading] = useState(true);
  const [registering, setRegistering] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const [registeredDevice, setRegisteredDevice] =
    useState<RegisteredGPSDevice | null>(null);
  const [deviceToken, setDeviceToken] = useState("");
  const [testDeviceToken, setTestDeviceToken] = useState("");
  const [copied, setCopied] = useState(false);
  const [latestLocation, setLatestLocation] =
    useState<GPSLocation | null>(null);
    // Real Android phone GPS tracking
  const [phoneGpsToken, setPhoneGpsToken] = useState("");
  const [phoneGpsSharing, setPhoneGpsSharing] = useState(false);
  const [phoneGpsStatus, setPhoneGpsStatus] = useState("Not sharing");
  const [phoneGpsPosition, setPhoneGpsPosition] = useState<{
    lat: number;
    lng: number;
    speedKmh: number | null;
  } | null>(null);
  const [phoneGpsLastSent, setPhoneGpsLastSent] = useState<string | null>(null);
  const [phoneGpsError, setPhoneGpsError] = useState("");

  const phoneGpsWatchId = useRef<number | null>(null);
  const phoneGpsLastSentAt = useRef(0);

  const canManageDevices = [
    "super_admin",
    "school_admin",
    "staff",
  ].includes(me.role);
  // Stop phone GPS tracking when this page is unmounted.
  useEffect(() => {
    return () => {
      if (phoneGpsWatchId.current !== null) {
        navigator.geolocation.clearWatch(phoneGpsWatchId.current);
        phoneGpsWatchId.current = null;
      }
    };
  }, []);

  useEffect(() => {
    let active = true;

    async function loadRoutes() {
      setLoading(true);
      setError("");

      try {
        const result = await api<TransportRoute[]>(
          "/api/operations/transport/routes",
        );

        if (active) {
          setRoutes(result);
          if (result.length > 0) {
            setSelectedRoute(result[0].id);
          }
        }
      } catch (err) {
        if (active) {
          setError(
            err instanceof Error
              ? err.message
              : "Unable to load transport routes.",
          );
        }
      } finally {
        if (active) setLoading(false);
      }
    }

    if (canManageDevices) {
      void loadRoutes();
    } else {
      setLoading(false);
    }

    return () => {
      active = false;
    };
  }, [canManageDevices]);

    useEffect(() => {
    let active = true;

    async function loadTransportStaff() {
      if (me.role === "staff") {
        return;
      }

      setLoadingTransportStaff(true);

      try {
        const result = await api<{ staff: TransportStaff[] }>(
          "/api/operations/transport/staff",
        );

        if (active) {
          setTransportStaff(result.staff);
        }
      } catch (err) {
        if (active) {
          setError(
            err instanceof Error
              ? err.message
              : "Unable to load Transport staff.",
          );
        }
      } finally {
        if (active) {
          setLoadingTransportStaff(false);
        }
      }
    }

    void loadTransportStaff();

    return () => {
      active = false;
    };
  }, [me.role]);

    useEffect(() => {
    let active = true;

    async function loadDriverManagementData() {
      if (!canManageDevices) return;

      setAssignmentLoading(true);

      try {
        const [phoneResult, assignmentResult] = await Promise.all([
          api<{ devices: RegisteredGPSDevice[] }>(
            "/api/operations/transport/gps/driver-phones",
          ),
          api<{ assignments: TransportDriverAssignment[] }>(
            "/api/operations/transport/gps/assignments",
          ),
        ]);

        if (active) {
          setDriverPhones(phoneResult.devices);
          setDriverAssignments(assignmentResult.assignments);
        }
      } catch (err) {
        if (active) {
          setError(
            err instanceof Error
              ? err.message
              : "Unable to load driver management data.",
          );
        }
      } finally {
        if (active) {
          setAssignmentLoading(false);
        }
      }
    }

    void loadDriverManagementData();

    return () => {
      active = false;
    };
  }, [canManageDevices]);

  useEffect(() => {
  let cancelled = false;

  async function loadRegisteredDevice() {
    if (!selectedRoute) {
      setRegisteredDevice(null);
      return;
    }

    try {
      const result = await api<{ devices: RegisteredGPSDevice[] }>(
        `/api/operations/transport/routes/${selectedRoute}/devices`
      );

      if (!cancelled) {
        setRegisteredDevice(result.devices[0] ?? null);
      }
    } catch {
      if (!cancelled) {
        setRegisteredDevice(null);
        setError("Unable to load GPS device status.");
      }
    }
  }

  void loadRegisteredDevice();

  return () => {
    cancelled = true;
  };
}, [selectedRoute]);

  const currentRoute = routes.find(
    (route) => route.id === selectedRoute,
  );

  async function registerDevice(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    setError("");
    setSuccess("");

    if (!selectedRoute || !deviceName.trim()) {
      setError("Please provide a device name and select a route.");
      return;
    }

    setRegistering(true);

    try {
      const result = await api<GPSDeviceRegistrationResponse>(
        "/api/operations/transport/gps/devices",
        {
          method: "POST",
          body: {
            device_type: "gps_tracker",
            device_name: deviceName.trim(),
            route_id: selectedRoute,
            staff_member_id: null,
          },
        },
      );

      setRegisteredDevice(result.device);
      setDeviceToken(result.device_token);
      setTestDeviceToken("");
      setCopied(false);

      setSuccess("GPS tracker registered successfully.");
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to register the GPS tracker.",
      );
    } finally {
      setRegistering(false);
    }
  }

  async function registerDriverPhone(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    setError("");
    setSuccess("");

    if (!phoneDeviceName.trim()) {
      setError("Please provide a name for the driver's phone.");
      return;
    }

    if (me.role !== "staff" && !selectedDriver) {
      setError("Please select a Transport staff member.");
      return;
    }

    setPhoneRegistering(true);

    try {
      const result = await api<GPSDeviceRegistrationResponse>(
        "/api/operations/transport/gps/devices",
        {
          method: "POST",
          body: {
            device_type: "driver_phone",
            device_name: phoneDeviceName.trim(),
            route_id: null,
            staff_member_id: me.role === "staff" ? null : selectedDriver,
          },
        },
      );

      setRegisteredPhoneDevice(result.device);
      setDriverPhones((current) => [
        result.device,
        ...current.filter((phone) => phone.id !== result.device.id),
      ]);
      setPhoneDeviceToken(result.device_token);
      setPhoneCopied(false);
      setSuccess(
        "Driver phone registered successfully. Copy its token for use on the driver's phone.",
      );
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to register the driver's phone.",
      );
    } finally {
      setPhoneRegistering(false);
    }
  }

    async function createDriverAssignment(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    setError("");
    setSuccess("");

    if (!selectedRoute || !selectedDriver || !selectedPhone) {
      setError("Select a route, Transport staff member, and registered phone.");
      return;
    }

    setAssignmentSubmitting(true);

    try {
      const result = await api<{ assignment: TransportDriverAssignment }>(
        "/api/operations/transport/gps/assignments",
        {
          method: "POST",
          body: {
            route_id: selectedRoute,
            staff_member_id: selectedDriver,
            device_id: selectedPhone,
            starts_at: new Date().toISOString(),
          },
        },
      );

      setDriverAssignments((current) => [
        result.assignment,
        ...current,
      ]);

      setSuccess("Driver successfully assigned to the selected route.");
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to create driver assignment.",
      );
    } finally {
      setAssignmentSubmitting(false);
    }
  }

  async function closeDriverAssignment(assignmentId: string) {
    setError("");
    setSuccess("");

    setAssignmentSubmitting(true);

    try {
      const result = await api<{ assignment: TransportDriverAssignment }>(
        `/api/operations/transport/gps/assignments/${assignmentId}/close`,
        {
          method: "PATCH",
          body: {
            ends_at: new Date().toISOString(),
          },
        },
      );

      setDriverAssignments((current) =>
        current.map((assignment) =>
          assignment.id === assignmentId
            ? result.assignment
            : assignment,
        ),
      );

      setSuccess("Driver assignment closed successfully.");
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to close driver assignment.",
      );
    } finally {
      setAssignmentSubmitting(false);
    }
  }

  async function copyDeviceToken() {
    if (!deviceToken) return;

    try {
      await navigator.clipboard.writeText(deviceToken);
      setCopied(true);
    } catch {
      setError(
        "Clipboard access failed. Select and copy the token manually.",
      );
    }
  }

  async function copyDriverPhoneToken() {
    if (!phoneDeviceToken) return;

    try {
      await navigator.clipboard.writeText(phoneDeviceToken);
      setPhoneCopied(true);
    } catch {
      setError("Unable to copy the driver's phone token.");
    }
  }


function stopPhoneGPSSharing() {
  if (phoneGpsWatchId.current !== null) {
    navigator.geolocation.clearWatch(phoneGpsWatchId.current);
    phoneGpsWatchId.current = null;
  }

  setPhoneGpsSharing(false);
  setPhoneGpsStatus("Stopped");
}

function startPhoneGPSSharing() {
  const token = phoneGpsToken.trim();

  if (!token) {
    setPhoneGpsError("Enter the Driver Android Phone device token.");
    return;
  }

  if (!selectedRoute) {
    setPhoneGpsError("Select a transport route first.");
    return;
  }

  if (!navigator.geolocation) {
    setPhoneGpsError("This browser does not support GPS location.");
    return;
  }

  setPhoneGpsError("");
  setPhoneGpsLastSent(null);
  phoneGpsLastSentAt.current = 0;
  setPhoneGpsStatus("Waiting for GPS permission and location...");

  const watchId = navigator.geolocation.watchPosition(
    async (position) => {
      const lat = position.coords.latitude;
      const lng = position.coords.longitude;
      const speedKmh =
        position.coords.speed === null
          ? null
          : Math.max(0, position.coords.speed * 3.6);

      setPhoneGpsPosition({ lat, lng, speedKmh });

      // Submit immediately, then at most once every 10 seconds.
      if (Date.now() - phoneGpsLastSentAt.current < 10000) {
        return;
      }

      phoneGpsLastSentAt.current = Date.now();

      try {
        const response = await fetch(
          "/api/operations/transport/gps/locations",
          {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              Authorization: `Bearer ${token}`,
            },
            body: JSON.stringify({
              route_id: selectedRoute,
              lat,
              lng,
              speed_kmh: speedKmh,
            }),
          },
        );

        const data = await response.json();

        if (!response.ok) {
          throw new Error(
            data.detail || "GPS location submission failed.",
          );
        }

        setPhoneGpsLastSent(new Date().toLocaleTimeString());
        setPhoneGpsStatus("Sharing live location");
        setPhoneGpsError("");
      } catch (err) {
        phoneGpsLastSentAt.current = 0;
        setPhoneGpsError(
          err instanceof Error
            ? err.message
            : "Unable to submit GPS location.",
        );
      }
    },
    (gpsError) => {
      const messages: Record<number, string> = {
        1: "Location permission denied. Allow location access in Chrome.",
        2: "Phone GPS location is currently unavailable.",
        3: "GPS request timed out. Please try again.",
      };

      setPhoneGpsError(
        messages[gpsError.code] || "Unable to access phone GPS.",
      );
      setPhoneGpsStatus("GPS unavailable");
    },
    {
      enableHighAccuracy: true,
      maximumAge: 5000,
      timeout: 20000,
    },
  );

  phoneGpsWatchId.current = watchId;
  setPhoneGpsSharing(true);
  setPhoneGpsStatus("GPS tracking started");
}

  async function sendTestGPSLocation() {
    const routeId =
      registeredDevice?.route_id ?? selectedRoute;
    const token = testDeviceToken.trim() || deviceToken;

    if (!token || !routeId) {
      setError("Please provide a GPS device token and select a route.");
      return;
    }

    setError("");
    setSuccess("");

    try {
      const response = await fetch(
        "/api/operations/transport/gps/locations",
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${token}`,
          },
          body: JSON.stringify({
            route_id: routeId,
            lat: 27.6780,
            lng: 85.2770,
            speed_kmh: 18.5,
          }),
        },
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.detail || "GPS submission failed.");
      }

      setSuccess("Test GPS location submitted successfully.");
      await loadLatestGPSLocation();
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to submit test GPS location.",
      );
    }
  }

async function loadLatestGPSLocation(showMessage = true) {
  if (!selectedRoute) {
    if (showMessage) {
      setError("Please select a transport route.");
    }
    return;
  }

  if (showMessage) {
    setRefreshing(true);
    setError("");
  }

  try {
    const result = await api<{
      location: GPSLocation | null;
    }>(
      `/api/operations/transport/routes/${selectedRoute}/latest-location`,
    );

    setLatestLocation(result.location);

    if (showMessage) {
      setSuccess(
        result.location
          ? "Latest GPS location retrieved successfully."
          : "No GPS location recorded for this route yet.",
      );
    }
  } catch (err) {
    setError(
      err instanceof Error
        ? err.message
        : "Unable to retrieve latest GPS location.",
    );
  } finally {
    if (showMessage) {
      setRefreshing(false);
    }
  }
}

useEffect(() => {
  if (!selectedRoute) {
    setLatestLocation(null);
    return;
  }

  void loadLatestGPSLocation(false);

  const intervalId = window.setInterval(() => {
    void loadLatestGPSLocation(false);
  }, 5000);

  return () => {
    window.clearInterval(intervalId);
  };
}, [selectedRoute]);

  if (!canManageDevices) {
    return (
      <main className="page" style={styles.page}>
        <h1>Transport Assistant</h1>
        <p style={styles.muted}>
          Transport tracking access is available only to authorized
          school administrators, Super Admins and Transport staff.
        </p>
      </main>
    );
  }

  return (
    <main className="page" style={styles.page}>
      {/* Header */}
      <header
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: 16,
          marginBottom: 28,
        }}
      >
        <div>
          <p style={styles.muted}>OPERATIONS / TRANSPORT</p>
          <h1 style={{ margin: "5px 0", fontSize: 28 }}>
            Transport Assistant
          </h1>
          <p style={styles.muted}>
            Manage routes, GPS devices and bus location information.
          </p>
        </div>

        <span
          style={{
            borderRadius: 30,
            padding: "8px 14px",
            background: "var(--surface)",
            border: "1px solid var(--border)",
            fontSize: 13,
          }}
        >
          ● School transport
        </span>
      </header>

      {/* Alerts */}
      {error && (
        <div
          role="alert"
          style={{
            padding: 14,
            marginBottom: 16,
            borderRadius: 9,
            background: "#FEF3F2",
            color: "#B42318",
          }}
        >
          {error}
        </div>
      )}

      {success && (
        <div
          role="status"
          style={{
            padding: 14,
            marginBottom: 16,
            borderRadius: 9,
            background: "#ECFDF3",
            color: "#067647",
          }}
        >
          {success}
        </div>
      )}

      {/* Overview */}
      <section
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(190px, 1fr))",
          gap: 16,
          marginBottom: 26,
        }}
      >
        <div style={styles.card}>
          <p style={styles.muted}>Active routes</p>
          <h2 style={{ fontSize: 30, margin: "8px 0" }}>
            {loading ? "—" : routes.length}
          </h2>
          <span style={styles.muted}>Available transport routes</span>
        </div>

        <div style={styles.card}>
          <p style={styles.muted}>Selected route</p>
          <h2 style={{ fontSize: 19, margin: "8px 0" }}>
            {currentRoute?.name ?? "None selected"}
          </h2>
          <span style={styles.muted}>
            {currentRoute?.vehicle_number || "No vehicle number"}
          </span>
        </div>

        <div style={styles.card}>
            <p style={styles.muted}>GPS device</p>

            <h2 style={{ fontSize: 19, margin: "8px 0" }}>
                {registeredDevice
                ? registeredDevice.is_active
                    ? "Active"
                    : "Inactive"
                : "No active tracker"}
            </h2>

            <span style={styles.muted}>
                {registeredDevice?.device_name ??
                "No GPS tracker registered for this route"}
            </span>

            {registeredDevice && (
                <p style={styles.muted}>
                Last connection:{" "}
                {registeredDevice.last_seen_at
                    ? new Date(registeredDevice.last_seen_at).toLocaleString()
                    : "No GPS data received yet"}
                </p>
            )}
        </div>

        <div style={styles.card}>
          <p style={styles.muted}>Latest GPS speed</p>
          <h2 style={{ fontSize: 30, margin: "8px 0" }}>
            {latestLocation?.speed_kmh ?? "—"}
            {latestLocation?.speed_kmh != null ? " km/h" : ""}
          </h2>
          <span style={styles.muted}>Most recently retrieved reading</span>
        </div>
      </section>

      {/* Route selector */}
      <section style={{ ...styles.card, marginBottom: 22 }}>
        <h2 style={{ fontSize: 19, marginTop: 0 }}>
          Route selection
        </h2>
        <p style={styles.muted}>
          Choose the route you want to monitor.
        </p>

        {loading ? (
          <p>Loading transport routes...</p>
        ) : routes.length === 0 ? (
          <p style={styles.muted}>
            No active routes were found for the selected school.
          </p>
        ) : (
          <div
            style={{
              display: "flex",
              flexWrap: "wrap",
              gap: 12,
              alignItems: "center",
            }}
          >
            <select
              value={selectedRoute}
              onChange={(event) => {
                setSelectedRoute(event.target.value);
                setLatestLocation(null);
              }}
              style={styles.field}
              aria-label="Select transport route"
            >
              {routes.map((route) => (
                <option key={route.id} value={route.id}>
                  {route.name}
                  {route.vehicle_number
                    ? ` — ${route.vehicle_number}`
                    : ""}
                </option>
              ))}
            </select>

            <button
              type="button"
              onClick={() => void loadLatestGPSLocation()}
              disabled={refreshing || !selectedRoute}
              style={{
                ...styles.button,
                background: "var(--surface)",
                color: "var(--text)",
              }}
            >
              {refreshing ? "Refreshing..." : "Refresh location"}
            </button>
          </div>
        )}

        {currentRoute && (
          <p style={{ ...styles.muted, marginTop: 14 }}>
            Driver: {currentRoute.driver_name || "Not assigned"} ·
            Vehicle: {currentRoute.vehicle_number || "Not assigned"}
          </p>
        )}
      </section>

      {/* Tracking map placeholder */}
      <section style={{ ...styles.card, marginBottom: 22 }}>
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            flexWrap: "wrap",
            gap: 12,
          }}
        >
          <div>
            <h2 style={{ fontSize: 19, margin: "0 0 6px" }}>
              Bus tracking
            </h2>
            <p style={styles.muted}>
              Latest available position for the selected route.
            </p>
          </div>

          <span style={styles.muted}>
            {latestLocation ? "Location available" : "Awaiting location"}
          </span>
        </div>

        <div
          style={{
            marginTop: 18,
            minHeight: 245,
            borderRadius: 12,
            border: "1px dashed var(--border)",
            background: "var(--surface)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            textAlign: "center",
            padding: 24,
          }}
        >
          <div>
            <div style={{ fontSize: 42 }}>📍</div>
            <h3 style={{ marginBottom: 8 }}>
              {latestLocation
                ? "Latest bus position retrieved"
                : "Live map coming next"}
            </h3>

            {latestLocation ? (
              <>
                <p style={styles.muted}>
                  {latestLocation.lat}, {latestLocation.lng}
                </p>
                <p style={styles.muted}>
                  Updated:{" "}
                  {new Date(latestLocation.recorded_at).toLocaleString()}
                </p>
              </>
            ) : (
              <p style={styles.muted}>
                GPS positions will be displayed on an interactive map
                in the next development phase.
              </p>
            )}

            <button
              type="button"
              onClick={() => void loadLatestGPSLocation()}
              disabled={refreshing || !selectedRoute}
              style={{
                ...styles.button,
                marginTop: 12,
                background: "var(--surface)",
                color: "var(--text)",
              }}
            >
              {refreshing ? "Checking..." : "Check latest position"}
            </button>
          </div>
        </div>

        {latestLocation && (
          <div
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))",
              gap: 14,
              marginTop: 18,
            }}
          >
            <div>
              <p style={styles.muted}>Latitude</p>
              <strong>{latestLocation.lat}</strong>
            </div>
            <div>
              <p style={styles.muted}>Longitude</p>
              <strong>{latestLocation.lng}</strong>
            </div>
            <div>
              <p style={styles.muted}>Speed</p>
              <strong>
                {latestLocation.speed_kmh ?? "Unavailable"} km/h
              </strong>
            </div>
            <div>
              <p style={styles.muted}>Recorded</p>
              <strong>
                {new Date(latestLocation.recorded_at).toLocaleTimeString()}
              </strong>
            </div>
          </div>
        )}
      </section>

      {/* GPS device registration */}
      <section style={{ ...styles.card, marginBottom: 22 }}>
        <h2 style={{ fontSize: 19, marginTop: 0 }}>
          GPS device management
        </h2>
        <p style={styles.muted}>
          Register a dedicated GPS tracker and connect it to an active
          transport route.
        </p>

        {routes.length > 0 && (
          <form onSubmit={registerDevice}>
            <div style={{ marginBottom: 16 }}>
              <label
                htmlFor="gps-device-name"
                style={{ display: "block", marginBottom: 7 }}
              >
                Device name
              </label>
              <input
                id="gps-device-name"
                type="text"
                value={deviceName}
                onChange={(event) => setDeviceName(event.target.value)}
                maxLength={120}
                required
                style={styles.field}
              />
            </div>

            <div style={{ marginBottom: 18 }}>
              <label
                htmlFor="gps-route"
                style={{ display: "block", marginBottom: 7 }}
              >
                Assign route
              </label>
              <select
                id="gps-route"
                value={selectedRoute}
                onChange={(event) => setSelectedRoute(event.target.value)}
                required
                style={styles.field}
              >
                {routes.map((route) => (
                  <option key={route.id} value={route.id}>
                    {route.name}
                    {route.vehicle_number
                      ? ` — ${route.vehicle_number}`
                      : ""}
                  </option>
                ))}
              </select>
            </div>

            <button
              type="submit"
              disabled={registering || loading}
              style={{
                ...styles.button,
                background: "var(--accent, #2457D6)",
                color: "#FFFFFF",
                border: "none",
              }}
            >
              {registering ? "Registering..." : "Register GPS tracker"}
            </button>
          </form>
        )}
                <div
          style={{
            marginTop: 24,
            paddingTop: 20,
            borderTop: "1px solid var(--border, #E5E7EB)",
          }}
        >
          <h3 style={{ marginTop: 0 }}>Driver Phone Registration</h3>

          <p style={styles.muted}>
            Register a Transport staff member's Android phone to send live GPS
            location from the driver's phone.
          </p>

          <form onSubmit={registerDriverPhone}>
            <div style={{ marginBottom: 16 }}>
              <label
                htmlFor="driver-phone-name"
                style={{ display: "block", marginBottom: 7 }}
              >
                Phone device name
              </label>

              <input
                id="driver-phone-name"
                type="text"
                value={phoneDeviceName}
                onChange={(event) => setPhoneDeviceName(event.target.value)}
                maxLength={120}
                required
                style={styles.field}
              />
            </div>

            {me.role !== "staff" && (
              <div style={{ marginBottom: 18 }}>
                <label
                  htmlFor="driver-staff"
                  style={{ display: "block", marginBottom: 7 }}
                >
                  Select Transport staff member
                </label>

                <select
                  id="driver-staff"
                  value={selectedDriver}
                  onChange={(event) => setSelectedDriver(event.target.value)}
                  required
                  style={styles.field}
                  disabled={loadingTransportStaff}
                >
                  <option value="">
                    {loadingTransportStaff
                      ? "Loading Transport staff..."
                      : "Select a driver"}
                  </option>

                  {transportStaff.map((staff) => (
                    <option key={staff.id} value={staff.id}>
                      {staff.full_name}
                      {staff.designation ? ` — ${staff.designation}` : ""}
                    </option>
                  ))}
                </select>
              </div>
            )}

            <button
              type="submit"
              disabled={phoneRegistering || loadingTransportStaff}
              style={{
                ...styles.button,
                background: "var(--accent, #2457D6)",
                color: "#FFFFFF",
                border: "none",
              }}
            >
              {phoneRegistering
                ? "Registering..."
                : "Register Driver Phone"}
            </button>
          </form>
        </div>

        {registeredPhoneDevice && phoneDeviceToken && (
          <div
            style={{
              marginTop: 20,
              padding: 16,
              border: "1px solid var(--border, #E5E7EB)",
              borderRadius: 10,
            }}
          >
            <h3 style={{ marginTop: 0 }}>Driver Phone Registered</h3>

            <p style={styles.muted}>
              Device: {registeredPhoneDevice.device_name}
            </p>

            <p style={styles.muted}>
              Copy this one-time token. It will not be shown again after
              leaving this page.
            </p>

            <input
              type="text"
              value={phoneDeviceToken}
              readOnly
              style={styles.field}
            />

            <button
              type="button"
              onClick={copyDriverPhoneToken}
              style={{
                ...styles.button,
                marginTop: 12,
                background: phoneCopied
                  ? "#15803D"
                  : "var(--accent, #2457D6)",
                color: "#FFFFFF",
                border: "none",
              }}
            >
              {phoneCopied ? "Token Copied" : "Copy Driver Phone Token"}
            </button>
          </div>
        )}
                {/* Driver Assignment Management */}
        {me.role !== "staff" && (
          <div
            style={{
              marginTop: 24,
              paddingTop: 20,
              borderTop: "1px solid var(--border, #E5E7EB)",
            }}
          >
            <h3 style={{ marginTop: 0 }}>Driver Assignment Management</h3>

            <p style={styles.muted}>
              Assign a registered driver's phone to a Transport staff
              member and an active bus route.
            </p>

            <form onSubmit={createDriverAssignment}>
              <div style={{ marginBottom: 16 }}>
                <label
                  htmlFor="assignment-driver"
                  style={{ display: "block", marginBottom: 7 }}
                >
                  Select driver
                </label>

                <select
                  id="assignment-driver"
                  value={selectedDriver}
                  onChange={(event) => setSelectedDriver(event.target.value)}
                  required
                  style={styles.field}
                  disabled={loadingTransportStaff}
                >
                  <option value="">Select a driver</option>

                  {transportStaff.map((staff) => (
                    <option key={staff.id} value={staff.id}>
                      {staff.full_name}
                      {staff.designation ? ` — ${staff.designation}` : ""}
                    </option>
                  ))}
                </select>
              </div>

              <div style={{ marginBottom: 16 }}>
                <label
                  htmlFor="assignment-route"
                  style={{ display: "block", marginBottom: 7 }}
                >
                  Select bus route
                </label>

                <select
                  id="assignment-route"
                  value={selectedRoute}
                  onChange={(event) => setSelectedRoute(event.target.value)}
                  required
                  style={styles.field}
                >
                  <option value="">Select a route</option>

                  {routes.map((route) => (
                    <option key={route.id} value={route.id}>
                      {route.name}
                      {route.vehicle_number
                        ? ` — ${route.vehicle_number}`
                        : ""}
                    </option>
                  ))}
                </select>
              </div>

              <div style={{ marginBottom: 18 }}>
                <label
                  htmlFor="assignment-phone"
                  style={{ display: "block", marginBottom: 7 }}
                >
                  Select registered Driver Phone
                </label>

                <select
                  id="assignment-phone"
                  value={selectedPhone}
                  onChange={(event) => setSelectedPhone(event.target.value)}
                  required
                  style={styles.field}
                >
                  <option value="">Select a registered phone</option>

                  {driverPhones.map((phone) => (
                    <option key={phone.id} value={phone.id}>
                      {phone.device_name}
                    </option>
                  ))}
                </select>

                {driverPhones.length === 0 && (
                  <p style={styles.muted}>
                    No active registered Driver Phones found.
                  </p>
                )}
              </div>

              <button
                type="submit"
                disabled={
                  assignmentSubmitting ||
                  assignmentLoading ||
                  driverPhones.length === 0 ||
                  loadingTransportStaff
                }
                style={{
                  ...styles.button,
                  background: "var(--accent, #2457D6)",
                  color: "#FFFFFF",
                  border: "none",
                }}
              >
                {assignmentSubmitting
                  ? "Assigning..."
                  : "Assign Driver to Route"}
              </button>
            </form>
          </div>
        )}

        {/* Assignment History */}
        <div
          style={{
            marginTop: 24,
            paddingTop: 20,
            borderTop: "1px solid var(--border, #E5E7EB)",
          }}
        >
          <h3 style={{ marginTop: 0 }}>Driver Assignment History</h3>

          {assignmentLoading ? (
            <p style={styles.muted}>Loading driver assignments...</p>
          ) : driverAssignments.length === 0 ? (
            <p style={styles.muted}>No driver assignments found.</p>
          ) : (
            <div style={{ display: "grid", gap: 12 }}>
              {driverAssignments.map((assignment) => {
                const driver = transportStaff.find(
                  (staff) => staff.id === assignment.staff_member_id,
                );

                const phone = driverPhones.find(
                  (item) => item.id === assignment.device_id,
                );

                const route = routes.find(
                  (item) => item.id === assignment.route_id,
                );

                return (
                  <div
                    key={assignment.id}
                    style={{
                      padding: 14,
                      border: "1px solid var(--border, #E5E7EB)",
                      borderRadius: 10,
                    }}
                  >
                    <p>
                      <strong>Driver:</strong>{" "}
                      {driver?.full_name ?? "Driver"}
                    </p>

                    <p>
                      <strong>Route:</strong>{" "}
                      {route?.name ?? "Route"}
                    </p>

                    <p>
                      <strong>Phone:</strong>{" "}
                      {phone?.device_name ?? "Registered phone"}
                    </p>

                    <p>
                      <strong>Started:</strong>{" "}
                      {new Date(assignment.starts_at).toLocaleString()}
                    </p>

                    <p>
                      <strong>Status:</strong>{" "}
                      {assignment.ends_at ? "Closed" : "Active"}
                    </p>

                    {!assignment.ends_at && me.role !== "staff" && (
                      <button
                        type="button"
                        disabled={assignmentSubmitting}
                        onClick={() =>
                          void closeDriverAssignment(assignment.id)
                        }
                        style={{
                          ...styles.button,
                          background: "#B91C1C",
                          color: "#FFFFFF",
                          border: "none",
                          marginTop: 8,
                        }}
                      >
                        Close Assignment
                      </button>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </section>

      {/* One-time device credentials */}
      {registeredDevice && deviceToken && (
        <section style={{ ...styles.card, marginBottom: 22 }}>
          <h2 style={{ fontSize: 19, marginTop: 0 }}>
            GPS tracker registered
          </h2>

          <p style={styles.muted}>
            Device: {registeredDevice.device_name}
          </p>
          <p style={styles.muted}>
            Status: {registeredDevice.is_active ? "Active" : "Inactive"}
          </p>

          <label
            htmlFor="new-gps-token"
            style={{ display: "block", marginBottom: 8 }}
          >
            One-time device token
          </label>

          <textarea
            id="new-gps-token"
            value={deviceToken}
            readOnly
            rows={3}
            style={{ ...styles.field, maxWidth: 650 }}
          />

          <p style={styles.muted}>
            Copy this token and store it securely. It will not be
            displayed again after leaving or refreshing this page.
          </p>

          <button
            type="button"
            onClick={copyDeviceToken}
            style={{
              ...styles.button,
              background: "var(--surface)",
              color: "var(--text)",
            }}
          >
            {copied ? "Copied" : "Copy device token"}
          </button>
        </section>
      )}

      {/* Existing device testing */}
      <section style={styles.card}>
        <h2 style={{ fontSize: 19, marginTop: 0 }}>
          GPS connection testing
        </h2>
        <p style={styles.muted}>
          Use an existing registered device token to submit a test
          location. This sends a simulated coordinate, not a physical
          bus position.
        </p>

        <label
          htmlFor="existing-gps-token"
          style={{ display: "block", marginBottom: 8 }}
        >
          Existing GPS device token
        </label>

        <input
          id="existing-gps-token"
          type="password"
          autoComplete="off"
          value={testDeviceToken}
          onChange={(event) => setTestDeviceToken(event.target.value)}
          placeholder="Enter existing device token"
          style={styles.field}
        />

        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            gap: 10,
            marginTop: 16,
          }}
        >
          <button
            type="button"
            onClick={sendTestGPSLocation}
            disabled={!testDeviceToken.trim() && !deviceToken}
            style={{
              ...styles.button,
              background: "var(--accent, #2457D6)",
              color: "#FFFFFF",
              border: "none",
            }}
          >
            Send test location
          </button>

          <button
            type="button"
            onClick={() => void loadLatestGPSLocation()}
            disabled={refreshing || !selectedRoute}
            style={{
              ...styles.button,
              background: "var(--surface)",
              color: "var(--text)",
            }}
          >
            Get latest location
          </button>
        </div>
      </section>

      {/* Real Android phone GPS tracking */}
      <section style={styles.card}>
        <h2 style={{ fontSize: 19, marginTop: 0 }}>
          Android Phone Live GPS
        </h2>

        <p style={styles.muted}>
          Use this Android phone as a live GPS device for the selected
          transport route. Keep this page open while sharing.
        </p>

        <label
          htmlFor="phone-live-gps-token"
          style={{ display: "block", marginBottom: 8 }}
        >
          Driver Android Phone device token
        </label>

        <input
          id="phone-live-gps-token"
          type="password"
          autoComplete="off"
          value={phoneGpsToken}
          onChange={(event) => setPhoneGpsToken(event.target.value)}
          placeholder="Enter Driver Android Phone token"
          disabled={phoneGpsSharing}
          style={styles.field}
        />

        <p style={styles.muted}>
          Selected route: {currentRoute?.name ?? "No route selected"}
        </p>

        <p>
          **Status:** {phoneGpsStatus}
        </p>

        {phoneGpsPosition && (
          <div style={{ marginTop: 12 }}>
            <p>
              **Latitude:** {phoneGpsPosition.lat.toFixed(6)}
            </p>
            <p>
              **Longitude:** {phoneGpsPosition.lng.toFixed(6)}
            </p>
            <p>
              **Speed:**{" "}
              {phoneGpsPosition.speedKmh === null
                ? "Not available"
                : `${phoneGpsPosition.speedKmh.toFixed(1)} km/h`}
            </p>
          </div>
        )}

        <p style={styles.muted}>
          Last successful submission: {phoneGpsLastSent ?? "Not submitted yet"}
        </p>

        {phoneGpsError && (
          <p role="alert" style={{ color: "#DC2626" }}>
            {phoneGpsError}
          </p>
        )}

        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            gap: 10,
            marginTop: 16,
          }}
        >
          <button
            type="button"
            onClick={startPhoneGPSSharing}
            disabled={phoneGpsSharing || !selectedRoute}
            style={{
              ...styles.button,
              background: "var(--accent, #2457D6)",
              color: "#FFFFFF",
              border: "none",
            }}
          >
            Start GPS Sharing
          </button>

          <button
            type="button"
            onClick={stopPhoneGPSSharing}
            disabled={!phoneGpsSharing}
            style={{
              ...styles.button,
              background: "var(--surface)",
              color: "var(--text)",
            }}
          >
            Stop GPS Sharing
          </button>
        </div>
      </section>
    </main>
  );
}
