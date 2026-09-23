/**
 * The two writes the console makes: a human's decision on an alert, and a
 * FaultLab injection. Both surface the backend's refusal verbatim (`client.ts`),
 * because a button that fails silently is the worst failure at a judging table.
 */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { postJson, type Schemas } from "./client";
import { alertQueryKey, alertsQueryKey } from "./queries";

export function useFeedback(alertId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["AlertFeedback"]) =>
      postJson<Schemas["AlertFeedbackAck"]>(`/api/v1/alerts/${encodeURIComponent(alertId)}/feedback`, body),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: alertQueryKey(alertId) });
      void client.invalidateQueries({ queryKey: alertsQueryKey });
    },
  });
}

export function useInject() {
  return useMutation({
    mutationFn: (body: Schemas["FaultInjectionRequest"]) =>
      postJson<Schemas["FaultInjectionAck"]>("/api/v1/faultlab/inject", body),
  });
}
