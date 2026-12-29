import { createContext, use, useState, type ReactNode } from "react";

interface Search {
  text: string;
  setText: (text: string) => void;
}

const SearchContext = createContext<Search>({ text: "", setText: () => {} });

export const useSearch = () => use(SearchContext);

/** Kept in memory, not in the address, because the address would hold a patient's name. */
export function SearchProvider({ children }: { children: ReactNode }) {
  const [text, setText] = useState("");
  return <SearchContext value={{ text, setText }}>{children}</SearchContext>;
}
