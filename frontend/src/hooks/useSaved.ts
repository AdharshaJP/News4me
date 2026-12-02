import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { savedApi } from "../services/endpoints";

const KEY = ["saved-ids"];

/** Saved state with optimistic toggling, shared by every story on the page. */
export function useSaved() {
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: KEY, queryFn: savedApi.ids, staleTime: 60_000 });
  const ids = new Set(data ?? []);

  const toggle = useMutation({
    mutationFn: async ({ id, saved }: { id: string; saved: boolean }) => (saved ? savedApi.unsave(id) : savedApi.save(id)),
    onMutate: async ({ id, saved }) => {
      await qc.cancelQueries({ queryKey: KEY });
      const prev = qc.getQueryData<string[]>(KEY) ?? [];
      qc.setQueryData<string[]>(KEY, saved ? prev.filter((x) => x !== id) : [...prev, id]);
      return { prev };
    },
    onError: (_e, _v, ctx) => ctx && qc.setQueryData(KEY, ctx.prev),
    onSettled: () => {
      qc.invalidateQueries({ queryKey: ["saved-list"] });
      qc.invalidateQueries({ queryKey: KEY });
    },
  });

  return { isSaved: (id: string) => ids.has(id), toggle: (id: string) => toggle.mutate({ id, saved: ids.has(id) }) };
}
