
let selectedSchoolId: string | null = null;

const listeners = new Set<() => void>();

export function setGlobalSelectedSchoolId(schoolId: string | null) {
  if (selectedSchoolId === schoolId) return;

  selectedSchoolId = schoolId;
  listeners.forEach((listener) => listener());
}

export function getGlobalSelectedSchoolId(): string | null {
  return selectedSchoolId;
}

export function subscribeToSchoolSelection(listener: () => void) {
  listeners.add(listener);

  return () => {
    listeners.delete(listener);
  };
}
