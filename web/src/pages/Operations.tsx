
import { useEffect, useState } from "react";
import { Link } from "react-router";
import { usePageTitle } from "../components/AppShell";
import { Icon, type IconName } from "../components/Icon";
import { ErrorBanner, Skeleton } from "../components/ui";
import { api } from "../lib/api";
import { useMe } from "../lib/auth";
import { useSchoolContext } from "../lib/schoolContext";

type AssistantId = "transport" | "reception" | "library" | "canteen";

interface Assistant {
  id: AssistantId;
  title: string;
  description: string;
  icon: IconName;
  to: string;
}

const ASSISTANTS: Assistant[] = [
  {
    id: "transport",
    title: "Transport Assistant",
    description: "Bus routes, boarding information and missed-boarding alerts.",
    icon: "bus",
    to: "/app/operations/transport",
  },
  {
    id: "reception",
    title: "Reception Assistant",
    description: "Pickup records, authorized contacts and student release verification.",
    icon: "shield",
    to: "/app/operations/reception",
  },
  {
    id: "library",
    title: "Library Assistant",
    description: "Search books, check loans and manage borrowing requests.",
    icon: "doc",
    to: "/app/operations/library",
  },
  {
    id: "canteen",
    title: "Canteen Assistant",
    description: "Canteen information and student allergen alerts.",
    icon: "check",
    to: "/app/operations/canteen",
  },
];

export default function Operations() {
  usePageTitle("Operations");

  const me = useMe();
  const {
    selectedSchoolId,
    selectedSchool,
    loading: schoolsLoading,
    error: schoolsError,
  } = useSchoolContext();

  const [available, setAvailable] = useState<AssistantId[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [retry, setRetry] = useState(0);

  const needsSchool = me.role === "super_admin" && !selectedSchoolId;

  useEffect(() => {
    let alive = true;

    if (needsSchool) {
      setAvailable([]);
      setLoading(false);
      setError(null);
      return () => {
        alive = false;
      };
    }

    setLoading(true);
    setError(null);

    api<{ assistants: AssistantId[] }>(
      "/api/operations/available-assistants",
    )
      .then((result) => {
        if (!alive) return;
        setAvailable(result.assistants);
      })
      .catch((err) => {
        if (!alive) return;
        setError(err);
      })
      .finally(() => {
        if (!alive) return;
        setLoading(false);
      });

    return () => {
      alive = false;
    };
  }, [needsSchool, selectedSchoolId, retry]);

  if (me.role === "super_admin" && schoolsLoading) {
    return (
      <div className="page">
        <h2>Operations</h2>
        <p className="muted">Loading schools...</p>
      </div>
    );
  }

  if (me.role === "super_admin" && schoolsError) {
    return (
      <div className="page">
        <h2>Operations</h2>
        <ErrorBanner error={schoolsError} />
      </div>
    );
  }

  return (
    <div className="page">
      <section className="hero">
        <div>
          <h2>Operations</h2>
          <p className="muted">
            School services and assistants in one place.
          </p>
          {me.role === "super_admin" && selectedSchool && (
            <p className="small muted">
              Selected school: <strong>{selectedSchool.name}</strong>
            </p>
          )}
        </div>
      </section>

      {needsSchool ? (
        <section className="panel">
          <div className="panel-body">
            <h3>No school selected</h3>
            <p className="muted">
              Select a school using the global school selector in the
              header before opening an Operations Assistant.
            </p>
          </div>
        </section>
      ) : (
        <>
          <ErrorBanner
            error={error}
            onRetry={() => setRetry((value) => value + 1)}
          />

          <section className="panel">
            <div className="panel-head">
              <h3>Your Operations Assistants</h3>
              <span className="small muted">
                {loading ? "Checking access..." : `${available.length} available`}
              </span>
            </div>

            <div className="panel-body">
              {loading ? (
                <div className="module-list">
                  {[0, 1, 2, 3].map((item) => (
                    <Skeleton key={item} className="line" />
                  ))}
                </div>
              ) : available.length ? (
                <div className="module-list">
                  {ASSISTANTS.filter((assistant) =>
                    available.includes(assistant.id),
                  ).map((assistant) => (
                    <Link
                      key={assistant.id}
                      className="module"
                      to={assistant.to}
                    >
                      <span className="module-icon">
                        <Icon name={assistant.icon} />
                      </span>
                      <span className="module-text">
                        <strong>{assistant.title}</strong>
                        <span className="muted small">
                          {assistant.description}
                        </span>
                      </span>
                      <span className="tag tag-ok">Open</span>
                    </Link>
                  ))}
                </div>
              ) : (
                <p className="muted">
                  No Operations Assistants are available for your account.
                </p>
              )}
            </div>
          </section>
        </>
      )}
    </div>
  );
}
