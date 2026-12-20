from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..types import UNSET, Unset
from typing import cast
from typing import cast, Union
from typing import Union

if TYPE_CHECKING:
  from ..models.export_file import ExportFile





T = TypeVar("T", bound="ExportSnapshot")



@_attrs_define
class ExportSnapshot:
    """ 
        Attributes:
            date (str):
            generated_at (str):
            licence (str):
            files (list['ExportFile']):
            notes (Union[None, Unset, str]):
     """

    date: str
    generated_at: str
    licence: str
    files: list['ExportFile']
    notes: Union[None, Unset, str] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.export_file import ExportFile
        date = self.date

        generated_at = self.generated_at

        licence = self.licence

        files = []
        for files_item_data in self.files:
            files_item = files_item_data.to_dict()
            files.append(files_item)



        notes: Union[None, Unset, str]
        if isinstance(self.notes, Unset):
            notes = UNSET
        else:
            notes = self.notes


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "date": date,
            "generated_at": generated_at,
            "licence": licence,
            "files": files,
        })
        if notes is not UNSET:
            field_dict["notes"] = notes

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.export_file import ExportFile
        d = dict(src_dict)
        date = d.pop("date")

        generated_at = d.pop("generated_at")

        licence = d.pop("licence")

        files = []
        _files = d.pop("files")
        for files_item_data in (_files):
            files_item = ExportFile.from_dict(files_item_data)



            files.append(files_item)


        def _parse_notes(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        notes = _parse_notes(d.pop("notes", UNSET))


        export_snapshot = cls(
            date=date,
            generated_at=generated_at,
            licence=licence,
            files=files,
            notes=notes,
        )


        export_snapshot.additional_properties = d
        return export_snapshot

    @property
    def additional_keys(self) -> list[str]:
        return list(self.additional_properties.keys())

    def __getitem__(self, key: str) -> Any:
        return self.additional_properties[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self.additional_properties[key] = value

    def __delitem__(self, key: str) -> None:
        del self.additional_properties[key]

    def __contains__(self, key: str) -> bool:
        return key in self.additional_properties
