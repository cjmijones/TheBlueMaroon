// hooks/userProfile.tsx
import { useEffect, useState } from "react";
import { UserProfile } from "../types";
import { api } from "../lib/api";
import { useSupabaseAuth } from "../providers/SupabaseAuthProvider";

export function useUserProfile(): UserProfile | null {
  const { user } = useSupabaseAuth();
  const userId = user?.id;
  const [result, setResult] = useState<{ userId: string; profile: UserProfile } | null>(null);

  useEffect(() => {
    if (!userId) return;
    let cancelled = false;

    const fetchProfile = async () => {
      try {
        const response = await api.get("/me");
        if (!cancelled) setResult({ userId, profile: response.data });
      } catch (err) {
        if (!cancelled) console.error("Error fetching user profile", err);
      }
    };

    void fetchProfile();
    return () => { cancelled = true; };
  }, [userId]);

  return result && result.userId === userId ? result.profile : null;
}
