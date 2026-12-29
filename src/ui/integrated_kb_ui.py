"""
Enhanced KB UI with Domain KB Integration
Streamlit components for managing KB Manager + Domain KB sync
"""

import streamlit as st
import pandas as pd
from datetime import datetime
from typing import Optional

from src.core.domain_kb_connector import create_domain_connector
from src.core.kb_manager_visual import create_kb_manager


class IntegratedKBUI:
    """
    Integrated UI for KB Manager ↔ Domain KB
    Manages both upload/management and domain knowledge integration.
    """
    
    def __init__(self):
        """Initialize integrated KB UI"""
        if "integrated_kb" not in st.session_state:
            st.session_state.integrated_kb = create_domain_connector()
        
        self.connector = st.session_state.integrated_kb
    
    def render_sync_dashboard(self):
        """Render sync status dashboard"""
        st.subheader("🔄 Domain KB Sync Dashboard")
        
        status = self.connector.get_sync_status()
        
        # Sync progress
        col1, col2, col3, col4 = st.columns(4)
        
        with col1:
            st.metric("📁 KB Items", status["kb_manager_items"])
        
        with col2:
            st.metric("✅ Synced", status["synced_to_domain_kb"])
        
        with col3:
            st.metric("⏳ Pending", status["pending_sync"])
        
        with col4:
            st.metric("📊 Progress", f"{status['sync_percentage']}%")
        
        # Progress bar
        st.progress(status["sync_percentage"] / 100, f"Sync Progress: {status['sync_percentage']}%")
        
        if status["last_sync_time"]:
            st.caption(f"Last sync: {status['last_sync_time']}")
    
    def render_pending_items(self):
        """Render pending items for sync"""
        st.subheader("⏳ Pending Sync Items")
        
        pending = self.connector.get_pending_items()
        
        if not pending:
            st.info("✅ All items synced!")
            return
        
        st.warning(f"⏳ {len(pending)} item(s) waiting to sync to Domain KB")
        
        # Display pending items
        for i, item in enumerate(pending):
            with st.expander(f"📄 {item.name} ({item.component})", expanded=(i == 0)):
                col1, col2, col3 = st.columns(3)
                
                with col1:
                    st.write(f"**Component:** {item.component}")
                    st.write(f"**Category:** {item.category}")
                
                with col2:
                    st.write(f"**Source:** {item.source}")
                    st.write(f"**Size:** {item.size_bytes / 1024:.1f} KB")
                
                with col3:
                    st.write(f"**Created:** {item.created_at.strftime('%Y-%m-%d %H:%M')}")
                    st.write(f"**Status:** {item.status.value}")
                
                if st.button(f"🔄 Sync Now", key=f"sync_{item.key}"):
                    with st.spinner("Syncing to Domain KB..."):
                        success, msg = self.connector.sync_item_to_domain_kb(item.key)
                        if success:
                            st.success(msg)
                            st.rerun()
                        else:
                            st.error(msg)
    
    def render_sync_all_button(self):
        """Render button to sync all items"""
        st.subheader("🚀 Batch Sync to Domain KB")
        
        col1, col2, col3 = st.columns(3)
        
        with col1:
            if st.button("🔄 Sync All Items", use_container_width=True):
                progress_bar = st.progress(0)
                status_text = st.empty()
                
                def progress_callback(update):
                    pct = update["current"] / update["total"]
                    progress_bar.progress(pct)
                    status_text.info(f"⏳ {update['message']}")
                
                result = self.connector.sync_all_to_domain_kb(progress_callback)
                
                progress_bar.progress(1.0)
                
                if result["failed"] == 0:
                    st.success(result["summary"])
                else:
                    st.warning(f"⚠️ {result['synced']}/{result['total']} synced, {result['failed']} failed")
                
                if result["errors"]:
                    with st.expander("🔴 Errors"):
                        for error in result["errors"]:
                            st.error(error)
                
                st.rerun()
        
        with col2:
            if st.button("✓ Validate Sync", use_container_width=True):
                result = self.connector.validate_sync()
                if result["valid"]:
                    st.success(result["summary"])
                else:
                    st.warning(result["summary"])
                    for issue in result["issues"]:
                        st.error(issue)
        
        with col3:
            if st.button("📋 View Synced Items", use_container_width=True):
                st.session_state.show_synced = not st.session_state.get("show_synced", False)
    
    def render_synced_items_table(self):
        """Render table of synced items"""
        if not st.session_state.get("show_synced", False):
            return
        
        st.subheader("✅ Synced Items")
        
        synced = self.connector.list_synced_items()
        
        if not synced:
            st.info("No items synced yet")
            return
        
        # Create dataframe
        df_data = []
        for item in synced:
            df_data.append({
                "📄 Item": item["item_name"],
                "🔗 Component": item["component"],
                "📍 Domain Doc ID": item["domain_doc_id"][:30] + "..." if len(item["domain_doc_id"]) > 30 else item["domain_doc_id"],
                "🕐 Synced": item["synced_at"][:10],
            })
        
        df = pd.DataFrame(df_data)
        st.dataframe(df, use_container_width=True, hide_index=True)
    
    def render_domain_kb_search(self):
        """Render Domain KB search interface"""
        st.subheader("🔍 Search Domain KB")
        
        col1, col2, col3 = st.columns([2, 1, 1])
        
        with col1:
            query = st.text_input(
                "Search query",
                placeholder="Search domain knowledge...",
                help="Search synced documents"
            )
        
        with col2:
            limit = st.selectbox("Results", [3, 5, 10, 15])
        
        with col3:
            component = st.selectbox(
                "Component Filter",
                options=["All"] + self.connector.kb_manager.get_components(),
                help="Filter by component"
            )
        
        if query:
            with st.spinner("Searching..."):
                results = self.connector.search_domain_kb(
                    query,
                    limit=limit,
                    component=component if component != "All" else None
                )
            
            if results:
                st.success(f"✅ Found {len(results)} result(s)")
                
                for i, result in enumerate(results, 1):
                    with st.expander(f"📄 Result {i} - {result['component']} ({result['category']})", expanded=(i == 1)):
                        # Content snippet
                        content_preview = result["content"][:200] + "..." if len(result["content"]) > 200 else result["content"]
                        st.write(content_preview)
                        
                        col1, col2, col3 = st.columns(3)
                        with col1:
                            st.metric("📊 Similarity", f"{result['similarity']:.1%}")
                        with col2:
                            st.write(f"**Source:** {result['source']}")
                        with col3:
                            st.write(f"**Component:** {result['component']}")
                        
                        if result["kb_item"]:
                            st.write("**Original KB Item:**")
                            st.json(result["kb_item"])
            else:
                st.info("No results found")
    
    def render_component_view(self):
        """View documents by component"""
        st.subheader("🏢 Documents by Component")
        
        components = self.connector.kb_manager.get_components()
        
        if not components:
            st.info("No components yet")
            return
        
        selected_component = st.selectbox(
            "Select component",
            components,
            help="View all documents for this component"
        )
        
        if selected_component:
            docs = self.connector.get_component_docs(selected_component)
            kb_items = self.connector.kb_manager.get_items_by_component(selected_component)
            
            # Show stats
            col1, col2, col3 = st.columns(3)
            with col1:
                st.metric("📄 Documents", len(docs))
            with col2:
                st.metric("📁 KB Items", len(kb_items))
            with col3:
                st.metric("✅ Synced", sum(1 for doc in docs if doc.get("kb_item")))
            
            # List documents
            st.write(f"**{selected_component} Documentation:**")
            for doc in docs:
                with st.expander(f"📄 {doc['source']} ({doc['category']})"):
                    st.write(doc["content"][:300] + "...")
                    if doc["kb_item"]:
                        st.write("✅ Synced to Domain KB")
                    else:
                        st.write("⏳ Awaiting sync")
    
    def render_main(self):
        """Render full integrated KB UI"""
        st.set_page_config(
            page_title="Domain KB Manager",
            page_icon="🧠",
            layout="wide"
        )
        
        # Sidebar navigation
        st.sidebar.title("🧠 Domain KB Manager")
        
        page = st.sidebar.radio(
            "Navigation",
            [
                "📊 Sync Dashboard",
                "⏳ Pending Items",
                "🚀 Batch Sync",
                "🔍 Search Domain KB",
                "🏢 By Component",
            ]
        )
        
        # Header
        st.title("🧠 Domain Knowledge Base Manager")
        st.caption(f"Integrated KB Manager ↔ Domain KB | Last updated: {datetime.now().strftime('%H:%M:%S')}")
        
        # Main content
        if page == "📊 Sync Dashboard":
            self.render_sync_dashboard()
            st.divider()
            self.render_pending_items()
        
        elif page == "⏳ Pending Items":
            self.render_pending_items()
            st.divider()
            if st.button("🔄 Refresh"):
                st.rerun()
        
        elif page == "🚀 Batch Sync":
            self.render_sync_all_button()
            st.divider()
            self.render_synced_items_table()
        
        elif page == "🔍 Search Domain KB":
            self.render_domain_kb_search()
        
        elif page == "🏢 By Component":
            self.render_component_view()
        
        # Footer
        st.divider()
        col1, col2, col3 = st.columns(3)
        with col1:
            st.caption("✅ KB Manager Status: Ready")
        with col2:
            st.caption("✅ Domain KB Status: Connected")
        with col3:
            sync_status = self.connector.get_sync_status()
            st.caption(f"📊 Sync: {sync_status['synced_to_domain_kb']}/{sync_status['kb_manager_items']}")


def run_integrated_kb_ui():
    """Run the integrated KB UI"""
    ui = IntegratedKBUI()
    ui.render_main()


if __name__ == "__main__":
    run_integrated_kb_ui()
