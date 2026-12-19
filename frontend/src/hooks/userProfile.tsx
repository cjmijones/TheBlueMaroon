import { useQuery } from "@tanstack/react-query";
import { UserProfile } from "../types";
import { api } from "../lib/api";
import { useSupabaseAuth } from "../providers/SupabaseAuthProvider";

export function useUserProfile(): UserProfile | null {
  const { user } = useSupabaseAuth();
  const userId = user?.id;

  const query = useQuery({
    queryKey: ["user-profile", userId],
    enabled: Boolean(userId),
    queryFn: async () => {
      const response = await api.get<UserProfile>("/me");
      return response.data;
    },
    staleTime: 30_000,
    retry: false,
  });

  return userId ? (query.data ?? null) : null;
}
