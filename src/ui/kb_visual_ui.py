"""
Visual Streamlit Components for Knowledge Base Manager
Provides polished UI components for KB operations with real-time feedback.
"""

import streamlit as st
from datetime import datetime
import pandas as pd
from pathlib import Path
from typing import Optional, List, Tuple

from src.core.kb_manager_visual import (
    create_kb_manager,
    KBItem,
    ItemStatus,
    OperationType,
)
from src.core.ux_helpers import StatusIndicators, ErrorMessages
from src.core.config_aws import get_config


class KBVisualUI:
    """Streamlit UI components for Knowledge Base Manager"""
    
    def __init__(self):
        """Initialize UI state"""
        if "kb_manager" not in st.session_state:
            st.session_state.kb_manager = create_kb_manager()
        
        if "last_operation" not in st.session_state:
            st.session_state.last_operation = None
        
        self.manager = st.session_state.kb_manager
    
    def render_header(self):
        """Render main header with stats"""
        col1, col2, col3 = st.columns(3)
        
        stats = self.manager.get_stats()
        
        with col1:
            st.metric("📊 Total Items", stats.total_items)
        with col2:
            st.metric("💾 Storage", f"{stats.total_size_mb:.2f} MB")
        with col3:
            st.metric(f"{stats.health_status}", f"{stats.active_items} Active")
    
    def render_quick_stats(self):
        """Render quick statistics dashboard"""
        stats = self.manager.get_stats()
        display_dict = stats.to_display_dict()
        
        st.subheader("📊 Knowledge Base Overview")
        
        cols = st.columns(len(display_dict))
        for col, (key, value) in zip(cols, display_dict.items()):
            with col:
                st.metric(key, value)
    
    def render_upload_section(self):
        """Render upload section with drag-drop and progress"""
        st.subheader("📤 Upload Documents")
        
        # Create two columns: uploader and preview
        col1, col2 = st.columns([2, 1])
        
        with col1:
            uploaded_files = st.file_uploader(
                "Drag and drop or click to upload",
                type=["pdf", "docx", "pptx", "xlsx", "csv", "json", "yaml", "txt", "md", "log", "xml"],
                accept_multiple_files=True,
                help="Supported formats: PDF, DOCX, PPTX, XLSX, CSV, JSON, YAML, TXT, MD, LOG, XML"
            )
            
            if uploaded_files:
                st.info(f"📁 {len(uploaded_files)} file(s) selected")
        
        with col2:
            category = st.selectbox(
                "Category",
                options=self.manager.get_categories() or ["General"],
                help="Knowledge category"
            )
            
            component = st.text_input(
                "Component",
                placeholder="e.g., 'auth', 'api'",
                help="Component name"
            )
        
        # Additional metadata
        col3, col4 = st.columns(2)
        with col3:
            source = st.text_input(
                "Source",
                placeholder="e.g., 'docs', 'team_wiki'",
                help="Document source"
            )
        
        with col4:
            if st.button("🚀 Upload", use_container_width=True):
                if not uploaded_files:
                    st.error("❌ Please select files to upload")
                elif not component or not source:
                    st.error("❌ Please fill in Component and Source")
                else:
                    self._handle_upload(uploaded_files, category, component, source)
    
    def _handle_upload(self, files, category, component, source):
        """Handle file upload with progress"""
        progress_bar = st.progress(0)
        status_text = st.empty()
        result_container = st.container()
        
        try:
            file_list = []
            for uploaded_file in files:
                # Save temp file
                temp_path = Path(f"temp/{uploaded_file.name}")
                temp_path.parent.mkdir(parents=True, exist_ok=True)
                temp_path.write_bytes(uploaded_file.getvalue())
                file_list.append((str(temp_path), category, component, source))
            
            # Update progress
            status_text.info("⏳ Uploading files...")
            progress_bar.progress(30)
            
            # Perform upload
            result = self.manager.upload_batch(file_list)
            
            # Cleanup temp files
            for temp_path, _, _, _ in file_list:
                Path(temp_path).unlink(missing_ok=True)
            
            progress_bar.progress(100)
            
            # Display result
            with result_container:
                summary = result.get_visual_summary()
                
                if result.status == "success":
                    st.success(f"✅ {result.items_successful}/{result.items_processed} files uploaded successfully!")
                elif result.status == "partial":
                    st.warning(f"⚠️ Partial success: {result.items_successful}/{result.items_processed} uploaded")
                else:
                    st.error(f"❌ Upload failed: {result.items_failed} errors")
                
                # Show summary table
                summary_df = pd.DataFrame([summary])
                st.dataframe(summary_df, use_container_width=True, hide_index=True)
                
                # Show errors if any
                if result.errors:
                    with st.expander("🔴 Errors"):
                        for error in result.errors:
                            st.error(error)
                
                # Show warnings if any
                if result.warnings:
                    with st.expander("⚠️ Warnings"):
                        for warning in result.warnings:
                            st.warning(warning)
            
            st.session_state.last_operation = result
            
        except Exception as e:
            st.error(f"❌ Upload failed: {str(e)}")
        finally:
            progress_bar.empty()
    
    def render_browse_section(self):
        """Render KB browse section"""
        st.subheader("🔍 Browse Knowledge Base")
        
        # Filters
        col1, col2, col3 = st.columns(3)
        
        with col1:
            search_query = st.text_input(
                "🔎 Search",
                placeholder="Search items...",
                help="Search by name, component, or source"
            )
        
        with col2:
            components = ["All"] + self.manager.get_components()
            selected_component = st.selectbox("Component", components)
        
        with col3:
            categories = ["All"] + self.manager.get_categories()
            selected_category = st.selectbox("Category", categories)
        
        # Search
        if search_query:
            items = self.manager.search_items(
                search_query,
                component=selected_component if selected_component != "All" else None,
                category=selected_category if selected_category != "All" else None,
            )
        else:
            items = list(self.manager.items_cache.values())
            if selected_component != "All":
                items = [i for i in items if i.component == selected_component]
            if selected_category != "All":
                items = [i for i in items if i.category == selected_category]
        
        # Display items
        if not items:
            st.info("📭 No items found")
        else:
            st.success(f"✅ Found {len(items)} item(s)")
            
            # Create dataframe
            df_data = []
            for item in items:
                status_icon = {
                    ItemStatus.ACTIVE: "✅",
                    ItemStatus.PENDING: "⏳",
                    ItemStatus.FAILED: "❌",
                    ItemStatus.ARCHIVED: "🗂️",
                }
                
                df_data.append({
                    "Status": status_icon.get(item.status, "?"),
                    "Name": item.name,
                    "Component": item.component,
                    "Category": item.category,
                    "Source": item.source,
                    "Size (KB)": f"{item.size_bytes / 1024:.2f}",
                    "Updated": item.updated_at.strftime("%Y-%m-%d %H:%M"),
                })
            
            df = pd.DataFrame(df_data)
            st.dataframe(df, use_container_width=True, hide_index=True)
            
            # Item details
            if st.checkbox("📋 Show Item Details"):
                selected_name = st.selectbox(
                    "Select item",
                    [item.name for item in items]
                )
                selected_item = next(i for i in items if i.name == selected_name)
                
                col1, col2 = st.columns(2)
                with col1:
                    st.write(f"**Name:** {selected_item.name}")
                    st.write(f"**Component:** {selected_item.component}")
                    st.write(f"**Category:** {selected_item.category}")
                    st.write(f"**Source:** {selected_item.source}")
                
                with col2:
                    st.write(f"**Size:** {selected_item.size_bytes / 1024:.2f} KB")
                    st.write(f"**Status:** {selected_item.status.value}")
                    st.write(f"**Created:** {selected_item.created_at}")
                    st.write(f"**Updated:** {selected_item.updated_at}")
                
                # Actions
                col_del, col_info = st.columns(2)
                with col_del:
                    if st.button("🗑️ Delete Item", use_container_width=True):
                        success, msg = self.manager.delete_item(selected_item.key)
                        if success:
                            st.success(msg)
                            st.rerun()
                        else:
                            st.error(msg)
                
                with col_info:
                    if st.button("ℹ️ View Details", use_container_width=True):
                        st.json(selected_item.to_dict())
    
    def render_management_section(self):
        """Render KB management section"""
        st.subheader("⚙️ Knowledge Base Management")
        
        col1, col2, col3 = st.columns(3)
        
        with col1:
            if st.button("🔄 Sync with Storage", use_container_width=True, help="Verify all items in storage"):
                progress_bar = st.progress(0)
                status_text = st.empty()
                
                status_text.info("⏳ Syncing...")
                progress_bar.progress(50)
                
                result = self.manager.sync_with_storage()
                
                progress_bar.progress(100)
                
                if result.status == "success":
                    st.success(f"✅ All {result.items_successful} items verified!")
                else:
                    st.warning(f"⚠️ Sync complete: {result.items_failed} issues found")
                
                if result.errors:
                    with st.expander("🔴 Issues"):
                        for error in result.errors:
                            st.error(error)
        
        with col2:
            if st.button("✓ Validate All Items", use_container_width=True, help="Validate KB metadata"):
                progress_bar = st.progress(0)
                status_text = st.empty()
                
                status_text.info("⏳ Validating...")
                progress_bar.progress(50)
                
                result = self.manager.validate_all_items()
                
                progress_bar.progress(100)
                
                if result.status == "success":
                    st.success(f"✅ All {result.items_successful} items valid!")
                else:
                    st.warning(f"⚠️ Validation complete: {result.items_failed} issues found")
        
        with col3:
            if st.button("❤️ Health Check", use_container_width=True, help="Check system health"):
                with st.expander("📊 Health Report", expanded=True):
                    report = self.manager.get_health_report()
                    
                    # Display status
                    st.metric("Overall Status", report["overall_status"])
                    
                    # System checks
                    st.write("**System Checks:**")
                    for check_name, check_result in report["system_checks"].items():
                        st.write(f"{check_result['status']} {check_name}: {check_result['message']}")
                    
                    # Storage status
                    st.write("**Storage Status:**")
                    st.write(f"{report['storage']['status']} {report['storage']['message']}")
    
    def render_analytics_section(self):
        """Render KB analytics"""
        st.subheader("📈 Analytics")
        
        stats = self.manager.get_stats()
        
        # Status breakdown
        col1, col2, col3, col4 = st.columns(4)
        with col1:
            st.metric("✅ Active", stats.active_items)
        with col2:
            st.metric("⏳ Pending", stats.pending_items)
        with col3:
            st.metric("❌ Failed", stats.failed_items)
        with col4:
            st.metric("🗂️ Archived", 0)
        
        # Storage breakdown by component
        components = self.manager.get_components()
        if components:
            st.write("**Storage by Component:**")
            component_data = []
            for comp in components:
                items = self.manager.get_items_by_component(comp)
                total_size = sum(i.size_bytes for i in items) / (1024 * 1024)
                component_data.append({"Component": comp, "Size (MB)": total_size, "Items": len(items)})
            
            df = pd.DataFrame(component_data)
            st.dataframe(df, use_container_width=True, hide_index=True)
            
            # Chart
            chart_df = df.set_index("Component")
            st.bar_chart(chart_df["Size (MB)"])
    
    def render_settings_section(self):
        """Render KB settings"""
        st.subheader("⚙️ Settings")
        
        config = get_config()
        
        col1, col2 = st.columns(2)
        
        with col1:
            st.write("**Deployment Environment:**")
            st.info(f"🌍 {config.environment.value}")
            
            st.write("**Storage Backend:**")
            st.info(f"💾 {config.kb_config.storage.backend.value}")
        
        with col2:
            st.write("**Embedding Provider:**")
            st.info(f"🧠 {config.embedding_config.provider.value}")
            
            st.write("**Configuration Loaded:**")
            st.success("✅ From environment variables")
        
        # Export configuration
        if st.checkbox("📋 Show Configuration"):
            config_dict = config.export_config()
            st.json(config_dict)
    
    def render_main(self):
        """Render main KB UI"""
        # Page config
        st.set_page_config(
            page_title="Knowledge Base Manager",
            page_icon="📚",
            layout="wide",
            initial_sidebar_state="expanded",
        )
        
        # Sidebar
        st.sidebar.title("📚 Knowledge Base Manager")
        
        page = st.sidebar.radio(
            "Navigation",
            [
                "📊 Dashboard",
                "📤 Upload",
                "🔍 Browse",
                "⚙️ Management",
                "📈 Analytics",
                "⚙️ Settings",
            ]
        )
        
        # Header
        col1, col2 = st.columns([3, 1])
        with col1:
            st.title("📚 Knowledge Base Manager")
        with col2:
            st.caption(f"Last updated: {datetime.now().strftime('%H:%M:%S')}")
        
        # Main content
        if page == "📊 Dashboard":
            self.render_quick_stats()
            st.divider()
            self.render_header()
        
        elif page == "📤 Upload":
            self.render_upload_section()
        
        elif page == "🔍 Browse":
            self.render_browse_section()
        
        elif page == "⚙️ Management":
            self.render_management_section()
        
        elif page == "📈 Analytics":
            self.render_analytics_section()
        
        elif page == "⚙️ Settings":
            self.render_settings_section()
        
        # Footer
        st.divider()
        col1, col2, col3 = st.columns(3)
        with col1:
            st.caption("🔄 Auto-refresh enabled")
        with col2:
            st.caption("✅ System operational")
        with col3:
            st.caption(f"🟢 {self.manager.get_stats().health_status}")


def run_kb_ui():
    """Run the KB UI"""
    ui = KBVisualUI()
    ui.render_main()


if __name__ == "__main__":
    run_kb_ui()
