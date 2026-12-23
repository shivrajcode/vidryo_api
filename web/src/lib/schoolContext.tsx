import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { api } from "./api";
import { useAuth } from "./auth";
import { setGlobalSelectedSchoolId } from "./schoolSelection";

export interface SchoolOption {
  id: string;
  name: string;
  code: string;
}

interface SchoolContextValue {
  schools: SchoolOption[];
  selectedSchoolId: string | null;
  selectedSchool: SchoolOption | null;
  loading: boolean;
  error: string | null;
  selectSchool: (schoolId: string | null) => void;
}

const SchoolContext = createContext<SchoolContextValue | null>(null);

export function SchoolContextProvider({ children }: { children: ReactNode }) {
  const { me, status } = useAuth();
  const [schools, setSchools] = useState<SchoolOption[]>([]);
  const [selectedSchoolId, setSelectedSchoolId] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;

    setSchools([]);
    setSelectedSchoolId(null);
    setGlobalSelectedSchoolId(null);
    setError(null);

    if (status !== "signed-in" || me?.role !== "super_admin") {
      setLoading(false);
      return () => {
        alive = false;
      };
    }

    setLoading(true);

    api<SchoolOption[]>("/api/schools")
      .then((result) => {
        if (alive) setSchools(result);
      })
      .catch((err: unknown) => {
        if (alive) {
          setError(err instanceof Error ? err.message : "Could not load schools");
        }
      })
      .finally(() => {
        if (alive) setLoading(false);
      });

    return () => {
      alive = false;
    };
  }, [me?.id, me?.role, status]);

  const selectSchool = useCallback((schoolId: string | null) => {
  if (schoolId !== null && !schools.some((school) => school.id === schoolId)) {
    return;
  }

  setGlobalSelectedSchoolId(schoolId);
  setSelectedSchoolId(schoolId);
}, [schools]);

  const selectedSchool = schools.find((school) => school.id === selectedSchoolId) ?? null;

  const value = useMemo(
    () => ({
      schools,
      selectedSchoolId,
      selectedSchool,
      loading,
      error,
      selectSchool,
    }),
    [schools, selectedSchoolId, selectedSchool, loading, error, selectSchool],
  );

  return <SchoolContext.Provider value={value}>{children}</SchoolContext.Provider>;
}

export function useSchoolContext() {
  const context = useContext(SchoolContext);
  if (!context) {
    throw new Error("useSchoolContext must be used inside SchoolContextProvider");
  }
  return context;
}
