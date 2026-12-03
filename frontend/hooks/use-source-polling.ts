"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError } from "@/lib/api/client";
import { listSources } from "@/lib/api/sources";
import type { SourceResponse } from "@/types/api";

const POLL_INTERVAL_MS = 3000;
const MAX_CONSECUTIVE_FAILURES = 3;

interface UseSourcePollingOptions {
  notebookId: string;
  enabled: boolean;
  hasActiveSources: boolean;
  onSourcesUpdate: (sources: SourceResponse[]) => void;
}

export function useSourcePolling({
  notebookId,
  enabled,
  hasActiveSources,
  onSourcesUpdate,
}: UseSourcePollingOptions) {
  const [consecutiveFailures, setConsecutiveFailures] = useState(0);
  const [pollingError, setPollingError] = useState<string | null>(null);
  const [retryTick, setRetryTick] = useState(0);

  const onUpdateRef = useRef(onSourcesUpdate);
  useEffect(() => {
    onUpdateRef.current = onSourcesUpdate;
  }, [onSourcesUpdate]);

  const isPausedByError = consecutiveFailures >= MAX_CONSECUTIVE_FAILURES;

  const retryPolling = useCallback(() => {
    setConsecutiveFailures(0);
    setPollingError(null);
    setRetryTick((t) => t + 1);
  }, []);

  const resetPollingErrors = useCallback(() => {
    setConsecutiveFailures(0);
    setPollingError(null);
  }, []);

  useEffect(() => {
    if (!enabled || !hasActiveSources || isPausedByError) {
      return undefined;
    }

    let cancelled = false;
    let timerId: ReturnType<typeof setTimeout> | null = null;
    let inFlightController: AbortController | null = null;
    let failures = consecutiveFailures;

    const clearPending = () => {
      if (timerId !== null) {
        clearTimeout(timerId);
        timerId = null;
      }
      if (inFlightController) {
        inFlightController.abort();
        inFlightController = null;
      }
    };

    const scheduleNext = (delayMs: number) => {
      if (cancelled || document.visibilityState === "hidden") return;
      timerId = setTimeout(() => {
        void runPoll();
      }, delayMs);
    };

    async function runPoll() {
      if (cancelled || document.visibilityState === "hidden") return;

      const controller = new AbortController();
      inFlightController = controller;

      try {
        const updated = await listSources(notebookId, 0, 100, controller.signal);
        if (cancelled) return;

        failures = 0;
        setConsecutiveFailures(0);
        setPollingError(null);
        onUpdateRef.current(updated);

        const stillActive = updated.some(
          (src) => src.status === "PENDING" || src.status === "PROCESSING",
        );
        if (stillActive) {
          scheduleNext(POLL_INTERVAL_MS);
        }
      } catch (err) {
        if (cancelled) return;
        if (err instanceof DOMException && err.name === "AbortError") {
          return;
        }
        // Auth expiration is handled globally by apiRequest -> AuthProvider.
        if (
          err instanceof ApiError &&
          (err.status === 401 || (err.status === 403 && err.detail === "Inactive user"))
        ) {
          return;
        }

        failures += 1;
        setConsecutiveFailures(failures);
        if (failures >= MAX_CONSECUTIVE_FAILURES) {
          setPollingError("Status updates paused due to connection errors.");
          return;
        }
        scheduleNext(POLL_INTERVAL_MS);
      } finally {
        if (inFlightController === controller) {
          inFlightController = null;
        }
      }
    }

    const handleVisibilityChange = () => {
      if (document.visibilityState === "hidden") {
        clearPending();
      } else if (!cancelled && !inFlightController) {
        clearPending();
        void runPoll();
      }
    };

    document.addEventListener("visibilitychange", handleVisibilityChange);
    if (document.visibilityState !== "hidden") {
      scheduleNext(retryTick > 0 && failures === 0 ? 0 : POLL_INTERVAL_MS);
    }

    return () => {
      cancelled = true;
      document.removeEventListener("visibilitychange", handleVisibilityChange);
      clearPending();
    };
    // Omit consecutiveFailures so incrementing up to cap does not reset active timers prematurely.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [notebookId, enabled, hasActiveSources, isPausedByError, retryTick]);

  return {
    isPolling: enabled && hasActiveSources && !isPausedByError,
    isPollingPaused: isPausedByError,
    pollingError,
    retryPolling,
    resetPollingErrors,
  };
}
