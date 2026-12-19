import axios, { AxiosAdapter, InternalAxiosRequestConfig } from "axios";
import { useEffect, useMemo } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";

export type CreatorApplication = {
  id: string;
  applicant_id: string;
  applicant_type: "individual" | "business";
  display_name: string;
  business_name: string | null;
  representative_role: string | null;
  creator_summary: string;
  audience_summary: string;
  sample_content_title: string;
  sample_content_summary: string;
  rights_statement: string;
  content_reference: string | null;
  status: "draft" | "submitted" | "changes_requested" | "approved";
  version: number;
  submitted_at: string | null;
  reviewed_at: string | null;
  feedback: string;
  created_at: string;
  updated_at: string;
};

export type ApplicationChanges = Pick<CreatorApplication, "applicant_type" | "display_name" | "business_name" | "representative_role" | "creator_summary" | "audience_summary" | "sample_content_title" | "sample_content_summary" | "rights_statement" | "content_reference">;
type Result = { application: CreatorApplication | null };
type SessionHandle = { userId: string; active: boolean; controller: AbortController };

function boundAdapter(token: string, handle: SessionHandle): AxiosAdapter {
  return async (config: InternalAxiosRequestConfig) => {
    if (!handle.active || handle.controller.signal.aborted || config.headers.get("Authorization") !== `Bearer ${token}`) throw new Error("Your session changed. Please retry.");
    return axios.getAdapter(api.defaults.adapter)(config);
  };
}

function useSessionRequests(userId: string, token: string) {
  const handle = useMemo<SessionHandle>(() => ({ userId, active: true, controller: new AbortController() }), [userId]);
  useEffect(() => {
    handle.active = true;
    return () => {
      handle.active = false;
      queueMicrotask(() => { if (!handle.active) handle.controller.abort(); });
    };
  }, [handle]);
  return () => {
    if (handle.userId !== userId || !handle.active || handle.controller.signal.aborted) throw new Error("Your session changed. Please retry.");
    return { headers: { Authorization: `Bearer ${token}` }, signal: handle.controller.signal, adapter: boundAdapter(token, handle) };
  };
}

function owned(application: CreatorApplication, userId: string) {
  if (application.applicant_id !== userId) throw new Error("Unable to load this application for the current account.");
  return application;
}

export function useCreatorApplication(userId: string, token: string) {
  const client = useQueryClient();
  const request = useSessionRequests(userId, token);
  const key = ["creator-application", userId];
  const application = useQuery({
    queryKey: key,
    refetchOnMount: "always",
    queryFn: async () => {
      const { data } = await api.get<Result>("/creator-application", request());
      if (data.application) owned(data.application, userId);
      return data;
    },
  });
  const updateCache = async (saved: CreatorApplication) => {
    await client.cancelQueries({ queryKey: key, exact: true });
    client.setQueryData<Result>(key, { application: saved });
  };
  const create = useMutation({
    mutationFn: async (body: Pick<ApplicationChanges, "applicant_type" | "display_name">) => {
      const { data } = await api.post<CreatorApplication>("/creator-application", body, request());
      return owned(data, userId);
    },
    onSuccess: updateCache,
  });
  const save = useMutation({
    mutationFn: async ({ changes, expectedVersion }: { changes: Partial<ApplicationChanges>; expectedVersion: number }) => {
      const { data } = await api.patch<CreatorApplication>("/creator-application", { ...changes, expected_version: expectedVersion }, request());
      return owned(data, userId);
    },
    onSuccess: updateCache,
  });
  const submit = useMutation({
    mutationFn: async (expectedVersion: number) => {
      const { data } = await api.post<CreatorApplication>("/creator-application/submit", { expected_version: expectedVersion }, request());
      return owned(data, userId);
    },
    onSuccess: updateCache,
  });
  return { application, create, save, submit };
}
