import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { errorMessage } from "../services/api";
import { threadApi } from "../services/endpoints";

const KEY = ["thread-article-ids"];

/** Follow state shared by every story on the page: article id -> thread id. */
export function useThreadFollows() {
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: KEY, queryFn: threadApi.articleIds, staleTime: 60_000, retry: false });
  const map = data ?? {};

  const refresh = () => {
    qc.invalidateQueries({ queryKey: KEY });
    qc.invalidateQueries({ queryKey: ["threads"] });
  };

  const follow = useMutation({
    mutationFn: (b: { article_id?: string; query?: string }) => threadApi.follow(b),
    onSuccess: refresh,
  });
  const unfollow = useMutation({ mutationFn: (threadId: string) => threadApi.unfollow(threadId), onSuccess: refresh });

  return {
    threadFor: (articleId: string): string | undefined => map[articleId],
    follow,
    unfollow,
    error: follow.error ? errorMessage(follow.error) : unfollow.error ? errorMessage(unfollow.error) : null,
  };
}
