"""
Domain Knowledge Learning Page
Educational interface for learning domain knowledge
Example: Video Domain Knowledge page
"""

import streamlit as st
import pandas as pd
from datetime import datetime
from typing import Dict, List, Optional
from pathlib import Path

from src.core.kb_manager_visual import create_kb_manager


class DomainKnowledgeLearning:
    """
    Domain Knowledge Learning page
    Teaches users about domain knowledge (e.g., video domain)
    Powered by documents uploaded via KB Manager
    """
    
    def __init__(self, domain_name: str = "Video Domain", component_focus: str = "video"):
        """
        Initialize domain learning page
        
        Args:
            domain_name: Name of the domain (e.g., "Video Domain", "Payment Domain")
            component_focus: Main component to focus on (e.g., "video", "payments")
        """
        self.kb_manager = create_kb_manager()
        self.domain_name = domain_name
        self.component_focus = component_focus
    
    def render_header(self):
        """Render domain learning header"""
        st.title(f"🎓 {self.domain_name} Learning Center")
        st.markdown(f"""
        Welcome to the **{self.domain_name} Learning Center**! 
        
        Explore comprehensive documentation about {self.domain_name.lower()} concepts, 
        architecture, best practices, and implementation details.
        """)
    
    def get_domain_topics(self) -> Dict[str, List[str]]:
        """Extract topics from KB documents"""
        items = self.kb_manager.get_items_by_component(self.component_focus)
        
        topics = {}
        for item in items:
            category = item.category or "General"
            if category not in topics:
                topics[category] = []
            topics[category].append(item.name)
        
        return topics
    
    def render_learning_path(self):
        """Render suggested learning path"""
        st.subheader("📚 Suggested Learning Path")
        
        topics = self.get_domain_topics()
        
        if not topics:
            st.info(f"No {self.domain_name} documents uploaded yet. Upload documents via KB Manager first!")
            return
        
        # Define learning paths for video domain
        learning_paths = {
            "Beginner": ["Overview", "Basics", "Introduction"],
            "Intermediate": ["Architecture", "Advanced Concepts", "Best Practices"],
            "Advanced": ["Performance", "Optimization", "Deep Dive"],
        }
        
        col1, col2, col3 = st.columns(3)
        
        with col1:
            st.markdown("### 🟢 Beginner")
            st.write("Start here to learn the fundamentals:")
            for topic in learning_paths["Beginner"]:
                if topic in topics:
                    st.write(f"✅ {topic}")
                else:
                    st.write(f"⏳ {topic} (Coming soon)")
        
        with col2:
            st.markdown("### 🟡 Intermediate")
            st.write("Deepen your understanding:")
            for topic in learning_paths["Intermediate"]:
                if topic in topics:
                    st.write(f"✅ {topic}")
                else:
                    st.write(f"⏳ {topic} (Coming soon)")
        
        with col3:
            st.markdown("### 🔴 Advanced")
            st.write("Master advanced topics:")
            for topic in learning_paths["Advanced"]:
                if topic in topics:
                    st.write(f"✅ {topic}")
                else:
                    st.write(f"⏳ {topic} (Coming soon)")
    
    def render_quick_reference(self):
        """Render quick reference cards"""
        st.subheader("⚡ Quick Reference")
        
        items = self.kb_manager.get_items_by_component(self.component_focus)
        
        if not items:
            return
        
        # Group by category
        categories = {}
        for item in items:
            cat = item.category or "General"
            if cat not in categories:
                categories[cat] = []
            categories[cat].append(item)
        
        # Display as columns
        cols = st.columns(min(3, len(categories)))
        
        for col, (category, docs) in zip(cols, list(categories.items())[:3]):
            with col:
                st.markdown(f"### {category}")
                for doc in docs[:3]:
                    st.write(f"📄 {doc.name}")
                if len(docs) > 3:
                    st.caption(f"+ {len(docs) - 3} more")
    
    def render_topics_browse(self):
        """Render topics browser"""
        st.subheader("🗂️ Browse Topics")
        
        items = self.kb_manager.get_items_by_component(self.component_focus)
        
        if not items:
            st.info(f"No {self.domain_name} documents yet. Upload via KB Manager!")
            return
        
        # Get unique categories
        categories = sorted(set(item.category or "General" for item in items))
        
        selected_category = st.selectbox(
            "Select Category",
            categories,
            help="Browse documents by category"
        )
        
        # Filter items
        category_items = [i for i in items if (i.category or "General") == selected_category]
        
        st.write(f"**{selected_category}** ({len(category_items)} documents)")
        
        # Display items as expandable cards
        for item in sorted(category_items, key=lambda x: x.name):
            with st.expander(f"📄 {item.name}", expanded=False):
                col1, col2 = st.columns([3, 1])
                
                with col1:
                    st.write(f"**Category:** {item.category}")
                    st.write(f"**Source:** {item.source}")
                    st.write(f"**Size:** {item.size_bytes / 1024:.1f} KB")
                    st.write(f"**Updated:** {item.updated_at.strftime('%Y-%m-%d %H:%M')}")
                
                with col2:
                    status_icon = "✅" if item.status.value == "active" else "⏳"
                    st.write(f"**Status:** {status_icon} {item.status.value}")
    
    def render_search_knowledge(self):
        """Render knowledge search"""
        st.subheader("🔍 Search Domain Knowledge")
        
        items = self.kb_manager.get_items_by_component(self.component_focus)
        
        if not items:
            st.info(f"No {self.domain_name} documents yet.")
            return
        
        search_query = st.text_input(
            "Search",
            placeholder=f"Search {self.domain_name.lower()} knowledge...",
            help="Search by document name, topic, or concept"
        )
        
        if search_query:
            # Simple text search
            results = [
                item for item in items
                if search_query.lower() in item.name.lower() or
                   search_query.lower() in (item.source or "").lower()
            ]
            
            if results:
                st.success(f"✅ Found {len(results)} document(s)")
                
                for result in results:
                    with st.expander(f"📄 {result.name}"):
                        st.write(f"**Source:** {result.source}")
                        st.write(f"**Category:** {result.category}")
                        st.write(f"**Size:** {result.size_bytes / 1024:.1f} KB")
                        st.write(f"**Created:** {result.created_at.strftime('%Y-%m-%d %H:%M')}")
                        
                        if st.button("📖 View Details", key=f"view_{result.key}"):
                            st.json(result.to_dict())
            else:
                st.info("No documents found. Try a different search term.")
    
    def render_learning_stats(self):
        """Render learning statistics"""
        st.subheader("📊 Domain Knowledge Statistics")
        
        items = self.kb_manager.get_items_by_component(self.component_focus)
        
        if not items:
            st.info("No documents yet.")
            return
        
        # Calculate stats
        total_docs = len(items)
        total_size_mb = sum(i.size_bytes for i in items) / (1024 * 1024)
        categories = len(set(i.category or "General" for i in items))
        
        col1, col2, col3, col4 = st.columns(4)
        
        with col1:
            st.metric("📄 Documents", total_docs)
        
        with col2:
            st.metric("💾 Total Size", f"{total_size_mb:.1f} MB")
        
        with col3:
            st.metric("🏷️ Categories", categories)
        
        with col4:
            st.metric("🕐 Latest", items[0].updated_at.strftime("%m-%d"))
        
        # Display breakdown
        st.write("**Documents by Category:**")
        
        category_counts = {}
        for item in items:
            cat = item.category or "General"
            category_counts[cat] = category_counts.get(cat, 0) + 1
        
        df_data = [{"Category": k, "Count": v} for k, v in sorted(category_counts.items())]
        df = pd.DataFrame(df_data)
        
        col1, col2 = st.columns([2, 1])
        with col1:
            st.bar_chart(df.set_index("Category")["Count"])
        with col2:
            st.dataframe(df, hide_index=True, use_container_width=True)
    
    def render_learning_modules(self):
        """Render learning modules (grouped by category)"""
        st.subheader("🎯 Learning Modules")
        
        items = self.kb_manager.get_items_by_component(self.component_focus)
        
        if not items:
            st.info("No modules available yet.")
            return
        
        # Group by category
        modules = {}
        for item in items:
            cat = item.category or "General"
            if cat not in modules:
                modules[cat] = []
            modules[cat].append(item)
        
        # Display as collapsible modules
        for module_name, docs in sorted(modules.items()):
            with st.expander(f"📚 {module_name} ({len(docs)} items)", expanded=False):
                for i, doc in enumerate(docs, 1):
                    st.markdown(f"""
                    **{i}. {doc.name}**
                    - Source: {doc.source}
                    - Size: {doc.size_bytes / 1024:.1f} KB
                    - Added: {doc.created_at.strftime('%Y-%m-%d')}
                    """)
    
    def render_main(self):
        """Render main domain learning page"""
        st.set_page_config(
            page_title=f"{self.domain_name} Learning",
            page_icon="🎓",
            layout="wide"
        )
        
        # Sidebar navigation
        st.sidebar.title(f"🎓 {self.domain_name}")
        
        page = st.sidebar.radio(
            "Learning Path",
            [
                "📚 Learning Path",
                "⚡ Quick Reference",
                "🗂️ Browse Topics",
                "🔍 Search",
                "📊 Statistics",
                "🎯 Modules",
            ]
        )
        
        # Header
        self.render_header()
        st.divider()
        
        # Main content
        if page == "📚 Learning Path":
            self.render_learning_path()
        
        elif page == "⚡ Quick Reference":
            self.render_quick_reference()
        
        elif page == "🗂️ Browse Topics":
            self.render_topics_browse()
        
        elif page == "🔍 Search":
            self.render_search_knowledge()
        
        elif page == "📊 Statistics":
            self.render_learning_stats()
        
        elif page == "🎯 Modules":
            self.render_learning_modules()
        
        # Footer
        st.divider()
        
        # Show info
        items = self.kb_manager.get_items_by_component(self.component_focus)
        col1, col2, col3 = st.columns(3)
        
        with col1:
            st.caption(f"✅ {len(items)} documents available")
        
        with col2:
            st.caption("📝 Manage documents via KB Manager")
        
        with col3:
            st.caption(f"🕐 Last updated: {datetime.now().strftime('%H:%M:%S')}")


def create_video_domain_learning():
    """Create Video Domain learning page"""
    return DomainKnowledgeLearning(
        domain_name="Video Domain",
        component_focus="video"
    )


def create_domain_learning(domain_name: str, component: str):
    """Factory function to create any domain learning page"""
    return DomainKnowledgeLearning(domain_name=domain_name, component_focus=component)


def run_domain_learning(domain_name: str = "Video Domain", component: str = "video"):
    """Run domain learning page"""
    learning = create_domain_learning(domain_name, component)
    learning.render_main()


if __name__ == "__main__":
    run_domain_learning()
