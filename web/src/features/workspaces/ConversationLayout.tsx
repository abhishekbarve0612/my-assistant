import { createContext, useContext } from "react";

/** Focus belongs to the shell so hiding navigation never remounts a conversation. */
export const ConversationLayout = createContext({ focused: false, setFocused: (_value: boolean) => {} });
export const useConversationLayout = () => useContext(ConversationLayout);
