import { create } from "zustand";

import {
  conversationsApi
} from "@/lib/api/conversations";

import type {
  Conversation
} from "@/types";


// ==========================================
// CONVERSATION STATE
// ==========================================

interface ConversationState {

  conversations: Conversation[];

  activeId: string | null;

  loading: boolean;

  searchQuery: string;

  fetchAll: () => Promise<void>;

  setActive: (
    id: string | null
  ) => void;

  setSearchQuery: (
    q: string
  ) => void;

  remove: (
    id: string
  ) => Promise<void>;

  upsertLocal: (
    conversation: Conversation
  ) => void;
}


// ==========================================
// CONVERSATION STORE
// ==========================================

export const useConversationStore =
  create<ConversationState>((set, get) => ({

    conversations: [],

    activeId: null,

    loading: false,

    searchQuery: "",


    // ======================================
    // FETCH ALL CONVERSATIONS
    // ======================================

    fetchAll: async () => {

      set({
        loading: true
      });

      try {

        const conversations =
          await conversationsApi.list();

        set({
          conversations,
          loading: false
        });

      } catch {

        set({
          loading: false
        });
      }
    },


    // ======================================
    // SET ACTIVE CONVERSATION
    // ======================================

    setActive: (id) =>

      set({
        activeId: id
      }),


    // ======================================
    // SEARCH QUERY
    // ======================================

    setSearchQuery: (searchQuery) =>

      set({
        searchQuery
      }),


    // ======================================
    // DELETE CONVERSATION
    // ======================================

    remove: async (id) => {

      const previous = get().conversations;


      // Optimistic UI update.
      set({

        conversations: previous.filter(
          (conversation) => conversation.id !== id
        )
      });


      try {

        await conversationsApi.remove(id);

      } catch {

        // Restore previous list on failure.
        set({
          conversations: previous
        });

        return;
      }


      // Clear active conversation if deleted.
      if (get().activeId === id) {

        set({
          activeId: null
        });
      }


      // Notify audio resource manager.
      if (typeof window !== "undefined") {

        window.dispatchEvent(

          new CustomEvent(
            "nuroflow:conversation-removed",
            {
              detail: id
            }
          )
        );
      }
    },


    // ======================================
    // INSERT OR UPDATE LOCAL CONVERSATION
    // ======================================

    upsertLocal: (conversation) =>

      set((state) => {

        const exists = state.conversations.some(
          (item) => item.id === conversation.id
        );

        return {

          conversations: exists

            ? state.conversations.map(
                (item) =>

                  item.id === conversation.id
                    ? conversation
                    : item
              )

            : [
                conversation,
                ...state.conversations
              ]
        };
      })
  }));