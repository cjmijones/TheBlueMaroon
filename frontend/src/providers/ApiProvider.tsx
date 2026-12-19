import { PropsWithChildren, useEffect, useMemo } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import {
  api,
  attachAuthHeader,
  wireGlobalErrorHandler,
} from "../lib/api";
import { useSupabaseAuth } from "./SupabaseAuthProvider";

export function ApiProvider({ children }: PropsWithChildren) {
  const { getAccessToken, user } = useSupabaseAuth();
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const queryClient = useMemo(() => new QueryClient(), [user?.id]);

  useEffect(() => () => {
    void queryClient.cancelQueries();
    queryClient.clear();
  }, [queryClient]);

  useEffect(() => {
    const requestInterceptor = attachAuthHeader(() => getAccessToken().catch(() => undefined));
    const responseInterceptor = wireGlobalErrorHandler(queryClient);

    return () => {
      api.interceptors.request.eject(requestInterceptor);
      api.interceptors.response.eject(responseInterceptor);
    };
  }, [getAccessToken, queryClient]);

  return (
    <QueryClientProvider key={user?.id ?? "signed-out"} client={queryClient}>
      {children}
    </QueryClientProvider>
  );
}
