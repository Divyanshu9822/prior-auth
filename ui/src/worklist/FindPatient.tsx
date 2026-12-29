import { Search } from "lucide-react";
import { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router";

import { useSearch } from "./search";

const PAUSE = 350;

export function FindPatient() {
  const { text, setText } = useSearch();
  const [typed, setTyped] = useState(text);
  const [last, setLast] = useState(text);
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const [place, setPlace] = useState(pathname);

  // The list's own "Clear search" button empties this box too.
  if (last !== text) {
    setLast(text);
    if (typed.trim() !== text) setTyped(text);
  }

  // Opening another page drops a search that has not started, so it cannot pull the person back.
  if (place !== pathname) {
    setPlace(pathname);
    if (typed.trim() !== text) setTyped(text);
  }

  useEffect(() => {
    if (typed.trim() === text) return;
    const timer = setTimeout(() => {
      setText(typed.trim());
      void navigate("/work");
    }, PAUSE);
    return () => clearTimeout(timer);
  }, [typed, text, setText, navigate]);

  return (
    <form className="find" role="search" onSubmit={(event) => event.preventDefault()}>
      <Search className="icon" aria-hidden />
      <label className="hidden-label" htmlFor="find">
        Find a patient
      </label>
      <input
        id="find"
        type="search"
        autoComplete="off"
        maxLength={100}
        placeholder="Find a patient by name, birth date or MRN"
        value={typed}
        onChange={(event) => setTyped(event.target.value)}
      />
    </form>
  );
}
